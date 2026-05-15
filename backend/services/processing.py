import os
import re
import sys
import shlex
import shutil
import subprocess
import tempfile
import logging
import glob
import threading
import traceback
from datetime import datetime
from services.job_storage import job_storage
from config import config
from logging_config import get_logger, log_with_context

logger = get_logger(__name__)


def _venv_python() -> str:
    """Interpreter path for subprocess shells (systemd/Celery often lack bare `python` on PATH)."""
    return shlex.quote(sys.executable)


class ProcessingService:
    """Service for handling custom PDB processing"""
    
    def __init__(self):
                                               
        self.COMMON_RESIDUES_SCRIPT = config.COMMON_RESIDUES_SCRIPT
        self.RHAPSODY_SCRIPT = config.RHAPSODY_SCRIPT
        self.RHAPSODY_DIR = config.RHAPSODY_DIR
        self.PDB_LIB_DIR = config.PDB_LIB_DIR
        self.MSA_LIB_DIR = config.MSA_LIB_DIR
                                      
        self.DIAMOND_BIN = getattr(config, "DIAMOND_BIN", None) or "diamond"
        self.DIAMOND_DB = getattr(config, "DIAMOND_DB", None)
        self.PDB_TO_FASTA_SCRIPT = getattr(config, "PDB_TO_FASTA_SCRIPT", None)
        self.DIAMOND_TO_SEQMSA_SCRIPT = getattr(config, "DIAMOND_TO_SEQMSA_SCRIPT", None)
        self.DIAMOND_THREADS = getattr(config, "DIAMOND_THREADS", 6)
    
    def _parse_pdb_residue_range(self, pdb_path):
        """Parse PDB file and return (min_residue, max_residue) tuple. Uses first model only (MODEL/ENDMDL)."""
        min_res = None
        max_res = None
        in_first_model = True
        try:
            with open(pdb_path, 'r') as fh:
                for line in fh:
                    if line.startswith("ENDMDL"):
                        in_first_model = False
                        continue
                    if not in_first_model or not line.startswith("ATOM  "):
                        continue
                    try:
                        resseq = int(line[22:26])
                        if min_res is None or resseq < min_res:
                            min_res = resseq
                        if max_res is None or resseq > max_res:
                            max_res = resseq
                    except (ValueError, IndexError):
                        continue
        except Exception as e:
            log_with_context(logger, logging.WARNING, f"Failed to parse PDB residue range", pdb_path=pdb_path, error=str(e))
            return None
        return (min_res, max_res) if min_res is not None and max_res is not None else None
    
    def parse_pdb_chains(self, pdb_path):
        """Parse PDB file and return list of available chain identifiers.
        Uses first model only (MODEL/ENDMDL). ATOM records only (no HETATM).
        Empty chain is represented as ' ' (space).
        """
        chains = set()
        in_first_model = True
        try:
            with open(pdb_path, 'r') as fh:
                for line in fh:
                    if line.startswith("ENDMDL"):
                        in_first_model = False
                        continue
                    if not in_first_model or not line.startswith("ATOM  "):
                        continue
                    try:
                        chain = line[21].strip() or " "                                  
                        chains.add(chain)
                    except (IndexError, ValueError):
                        continue
        except Exception as e:
            log_with_context(logger, logging.WARNING, f"Failed to parse PDB chains", pdb_path=pdb_path, error=str(e))
            return []
                                                       
        sorted_chains = sorted(chains, key=lambda x: (x != " ", x))
        return sorted_chains
    
    def parse_pdb_chains_with_ranges(self, pdb_path):
        """Parse PDB and return list of { chain_id, first_residue, last_residue }. Uses first model only (MODEL/ENDMDL)."""
        chain_min_max = {}                               
        in_first_model = True
        try:
            with open(pdb_path, 'r', encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    if line.startswith("ENDMDL"):
                        in_first_model = False
                        continue
                    if not in_first_model or not line.startswith("ATOM  "):
                        continue
                    try:
                        chain = line[21].strip() or " "
                        resseq = int(line[22:26])
                        if chain not in chain_min_max:
                            chain_min_max[chain] = [None, None]
                        mn, mx = chain_min_max[chain]
                        if mn is None or resseq < mn:
                            chain_min_max[chain][0] = resseq
                        if mx is None or resseq > mx:
                            chain_min_max[chain][1] = resseq
                    except (ValueError, IndexError):
                        continue
        except Exception as e:
            log_with_context(logger, logging.WARNING, "Failed to parse PDB chains/ranges", pdb_path=pdb_path, error=str(e))
            return []
        sorted_chains = sorted(chain_min_max.keys(), key=lambda x: (x != " ", x))
        return [
            {"chain": c, "firstResidue": chain_min_max[c][0], "lastResidue": chain_min_max[c][1]}
            for c in sorted_chains
            if chain_min_max[c][0] is not None and chain_min_max[c][1] is not None
        ]
    
    def _discover_fragments(self, uniprot_id):
        """Discover all available fragments for a UniProt ID.
        Returns list of tuples: [(fragment_name, pdb_path, msa_path, (start, end)), ...]
        Example: [('F1', '/path/to/AF-P12345-F1-model_v4.pdb', '/path/to/AF-P12345-F1-model_v4.seqmsa', (1, 1400)), ...]
        """
        fragments = []
        
                                                                                 
        pattern = os.path.join(self.PDB_LIB_DIR, f"AF-{uniprot_id}-F*-model_v4.pdb")
        pdb_files = glob.glob(pattern)
        
        for pdb_path in sorted(pdb_files):
                                                                                 
            basename = os.path.basename(pdb_path)
            match = re.search(rf"AF-{re.escape(uniprot_id)}-F(\d+)-model_v4\.pdb", basename)
            if not match:
                continue
            
            fragment_name = f"F{match.group(1)}"
            msa_path = os.path.join(self.MSA_LIB_DIR, basename.replace('.pdb', '.seqmsa'))
            
                                                   
            residue_range = self._parse_pdb_residue_range(pdb_path)
            if residue_range is None:
                log_with_context(logger, logging.WARNING, f"Could not parse residue range for fragment", fragment=fragment_name, pdb_path=pdb_path)
                continue
            
            fragments.append((fragment_name, pdb_path, msa_path, residue_range))
        
        return fragments
    
    def _score_fragment(self, frag_range, custom_range):
        """Score a fragment based on coverage and padding.
        Returns (score, coverage_ratio, total_padding, balance_score)
        """
        frag_start, frag_end = frag_range
        custom_min, custom_max = custom_range
        
                            
        overlap_start = max(custom_min, frag_start)
        overlap_end = min(custom_max, frag_end)
        overlap_length = max(0, overlap_end - overlap_start + 1)
        custom_length = custom_max - custom_min + 1
        coverage_ratio = overlap_length / custom_length if custom_length > 0 else 0.0
        
                                                         
        left_padding = max(0, custom_min - frag_start)
        right_padding = max(0, frag_end - custom_max)
        total_padding = left_padding + right_padding
        
                                 
        if total_padding > 0:
            balance_score = 1.0 - (abs(left_padding - right_padding) / max(total_padding, 1))
        else:
            balance_score = 0.5                       
        
                                                                                           
        score = (coverage_ratio * 10000) + (total_padding * 10) + balance_score
        
        return (score, coverage_ratio, total_padding, balance_score)
    
    def _select_best_fragment(self, uniprot_id, custom_pdb_path, job_id):
        """Select the best fragment for a custom PDB based on coverage and padding.
        Returns (fragment_name, pdb_path, msa_path) or None if no fragments found.
        """
                                               
        custom_range = self._parse_pdb_residue_range(custom_pdb_path)
        if custom_range is None:
            log_with_context(logger, logging.WARNING, f"Could not parse custom PDB residue range, falling back to F1", job_id=job_id, custom_pdb=custom_pdb_path)
                             
            f1_pdb = os.path.join(self.PDB_LIB_DIR, f"AF-{uniprot_id}-F1-model_v4.pdb")
            f1_msa = os.path.join(self.MSA_LIB_DIR, f"AF-{uniprot_id}-F1-model_v4.seqmsa")
            if os.path.exists(f1_pdb):
                return ("F1", f1_pdb, f1_msa)
            return None
        
        custom_min, custom_max = custom_range
        job_storage.append_log(job_id, f"Custom PDB residue range: {custom_min}-{custom_max}")
        
                                          
        fragments = self._discover_fragments(uniprot_id)
        if not fragments:
            log_with_context(logger, logging.WARNING, f"No fragments found, falling back to F1", job_id=job_id, uniprot_id=uniprot_id)
                             
            f1_pdb = os.path.join(self.PDB_LIB_DIR, f"AF-{uniprot_id}-F1-model_v4.pdb")
            f1_msa = os.path.join(self.MSA_LIB_DIR, f"AF-{uniprot_id}-F1-model_v4.seqmsa")
            if os.path.exists(f1_pdb):
                return ("F1", f1_pdb, f1_msa)
            return None
        
                             
        scored_fragments = []
        for frag_name, frag_pdb, frag_msa, frag_range in fragments:
            score, coverage, padding, balance = self._score_fragment(frag_range, custom_range)
            scored_fragments.append((score, frag_name, frag_pdb, frag_msa, frag_range, coverage, padding, balance))
            log_with_context(
                logger, logging.DEBUG,
                f"Fragment scored",
                job_id=job_id,
                fragment=frag_name,
                frag_range=frag_range,
                custom_range=custom_range,
                score=score,
                coverage=coverage,
                padding=padding,
                balance=balance
            )
        
                                       
        scored_fragments.sort(key=lambda x: x[0], reverse=True)
        
                              
        best = scored_fragments[0]
        best_frag_name, best_frag_pdb, best_frag_msa, best_frag_range, best_coverage, best_padding, best_balance = best[1:]
        
        job_storage.append_log(
            job_id,
            f"Selected fragment {best_frag_name} (range: {best_frag_range[0]}-{best_frag_range[1]}, "
            f"coverage: {best_coverage:.2%}, padding: {best_padding}, balance: {best_balance:.2f})"
        )
        
        log_with_context(
            logger, logging.INFO,
            f"Selected best fragment for custom PDB",
            job_id=job_id,
            uniprot_id=uniprot_id,
            custom_range=custom_range,
            selected_fragment=best_frag_name,
            fragment_range=best_frag_range,
            coverage=best_coverage,
            padding=best_padding,
            balance=best_balance,
            total_fragments=len(fragments)
        )
        
        return (best_frag_name, best_frag_pdb, best_frag_msa)

    @staticmethod
    def _extract_chain_pdb(src_pdb_path: str, dest_pdb_path: str, chain: str) -> None:
        """Write a PDB with only ATOM lines for the given chain. Same rules as parse_pdb_chains:
        first model only (stop at ENDMDL), ATOM only (no HETATM), chain from column 22: line[21].strip() or ' '."""
        chain_char = (chain or " ").strip() or " "
        in_first_model = True
        with open(src_pdb_path, "r") as f_in, open(dest_pdb_path, "w") as f_out:
            for line in f_in:
                if line.startswith("ENDMDL"):
                    in_first_model = False
                    continue
                if not in_first_model:
                    continue
                if line.startswith("ATOM  ") and len(line) > 21:
                    line_chain = line[21].strip() or " "
                    if line_chain == chain_char:
                        f_out.write(line)
            f_out.write("END\n")

    def _run_and_stream_log(self, job_id: str, cmd, prefix_stdout: str, prefix_stderr: str, cwd=None, shell=False):
        """Run a subprocess and stream stdout/stderr to the job log in real time. Returns (returncode, stdout_str, stderr_str)."""
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, cwd=cwd, shell=shell
        )
        stdout_lines, stderr_lines = [], []

        def read_stream(stream, prefix, acc):
            for line in iter(stream.readline, ""):
                line = line.rstrip()
                acc.append(line)
                if line:
                    job_storage.append_log(job_id, prefix + line)
            stream.close()

        t_out = threading.Thread(target=read_stream, args=(proc.stdout, prefix_stdout, stdout_lines))
        t_err = threading.Thread(target=read_stream, args=(proc.stderr, prefix_stderr, stderr_lines))
        t_out.daemon = True
        t_err.daemon = True
        t_out.start()
        t_err.start()
        proc.wait()
        t_out.join(timeout=5)
        t_err.join(timeout=5)
        return proc.returncode, "\n".join(stdout_lines), "\n".join(stderr_lines)

    def process_custom_pdb_diamond(self, job_id: str, uploaded_pdb_path: str, email: str, start: int = None, end: int = None, chain: str = 'A'):
        """PDB-only path: extract sequence from PDB, run Diamond BLAST to build MSA, then Rhapsody."""
        uniprot_id = None                                    
        try:
                                     
            if not all([self.DIAMOND_BIN, self.DIAMOND_DB, self.PDB_TO_FASTA_SCRIPT, self.DIAMOND_TO_SEQMSA_SCRIPT]):
                raise RuntimeError(
                    "Diamond BLAST pipeline is not configured. Set DIAMOND_BIN, DIAMOND_DB, "
                    "PDB_TO_FASTA_SCRIPT, DIAMOND_TO_SEQMSA_SCRIPT. Or provide a UniProt ID when using a custom PDB."
                )
            for path_attr in ["DIAMOND_DB", "PDB_TO_FASTA_SCRIPT", "DIAMOND_TO_SEQMSA_SCRIPT"]:
                p = getattr(self, path_attr)
                if not os.path.exists(p):
                    raise FileNotFoundError(f"Diamond config path does not exist: {path_attr}={p}")

            job_storage.append_log(job_id, "Starting PDB-only (Diamond BLAST) pipeline")
            job_storage.append_log(job_id, "Extract sequence from PDB → Diamond BLAST → MSA → Rhapsody-2")

            job_root = os.path.join(config.DATA_ROOT, "jobs", job_id)
            outputs_dir = os.path.join(job_root, "outputs")
            work_dir = os.path.join(job_root, "work")
            os.makedirs(outputs_dir, exist_ok=True)
            os.makedirs(work_dir, exist_ok=True)
            job_storage.set_job_outputs_dir(job_id, outputs_dir)

            job_rhapsody_dir = os.path.join(job_root, "code_run")
            job_storage.append_log(job_id, f"Creating job-specific rhapsody directory: {job_rhapsody_dir}")
            if os.path.exists(job_rhapsody_dir):
                shutil.rmtree(job_rhapsody_dir)
            shutil.copytree(self.RHAPSODY_DIR, job_rhapsody_dir)

            chain_param = chain if chain else 'A'
            pdb_stem = os.path.splitext(os.path.basename(uploaded_pdb_path))[0]

                                                                                                
            job_storage.update_job_status(job_id, "processing", "Extracting sequence from PDB...")
            job_storage.append_log(job_id, "[1/3] Running pdb_to_fasta...")
            query_fasta = os.path.join(work_dir, "query.fasta")
            cmd_fasta = [
                "python", self.PDB_TO_FASTA_SCRIPT,
                uploaded_pdb_path,
                "--chain", chain_param,
                "--name", pdb_stem,
                "-o", query_fasta,
            ]
            result_a = subprocess.run(cmd_fasta, capture_output=True, text=True)
            if result_a.stdout:
                for line in result_a.stdout.strip().splitlines():
                    job_storage.append_log(job_id, f"  [pdb_to_fasta] {line}")
            if result_a.stderr:
                for line in result_a.stderr.strip().splitlines():
                    job_storage.append_log(job_id, f"  [pdb_to_fasta stderr] {line}")
            if result_a.returncode != 0:
                raise RuntimeError(f"pdb_to_fasta failed: {result_a.stderr}")
            if not os.path.exists(query_fasta) or os.path.getsize(query_fasta) == 0:
                raise RuntimeError("pdb_to_fasta produced no output")
            job_storage.append_log(job_id, "pdb_to_fasta completed.")

                                             
            job_storage.update_job_status(job_id, "processing", "Searching for similar proteins...")
            job_storage.append_log(job_id, "[2/3] Running Diamond BLAST (this may take a few minutes)...")
            seqmsa_dir = os.path.join(work_dir, "seqmsa")
            xml_path = os.path.join(work_dir, "diamond_results.xml.gz")
            cmd_diamond = [
                "python", self.DIAMOND_TO_SEQMSA_SCRIPT,
                "--fasta", query_fasta,
                "--db", self.DIAMOND_DB,
                "--outdir", seqmsa_dir,
                "--diamond", self.DIAMOND_BIN,
                "--threads", str(self.DIAMOND_THREADS),
                "--outxml", xml_path,
            ]
            returncode_b, out_b, err_b = self._run_and_stream_log(
                job_id, cmd_diamond, "  [diamond] ", "  [diamond stderr] "
            )
            if returncode_b != 0:
                raise RuntimeError(f"Diamond BLAST failed: {err_b}")
            job_storage.append_log(job_id, "Diamond BLAST completed.")
            seqmsa_src = os.path.join(seqmsa_dir, f"{pdb_stem}.seqmsa")
            if not os.path.exists(seqmsa_src) or os.path.getsize(seqmsa_src) == 0:
                raise FileNotFoundError(f"Diamond did not produce {pdb_stem}.seqmsa")

                                                    
            job_storage.update_job_status(job_id, "processing", "Generating predictions...")
            job_storage.append_log(job_id, "[3/3] Running Rhapsody pipeline...")
            job_msa_dir = os.path.join(job_rhapsody_dir, "lib", "MSA")
            os.makedirs(job_msa_dir, exist_ok=True)
            temp_pdb_dest = os.path.join(job_rhapsody_dir, f"{pdb_stem}.pdb")
            temp_seqmsa = os.path.join(job_msa_dir, f"{pdb_stem}.seqmsa")
            self._extract_chain_pdb(uploaded_pdb_path, temp_pdb_dest, chain_param)
            shutil.copy2(seqmsa_src, temp_seqmsa)
            job_storage.append_log(job_id, f"Extracted chain {chain_param!r} to code_run/{pdb_stem}.pdb; copied MSA to lib/MSA/{pdb_stem}.seqmsa.")

            job_rhapsody_script = os.path.join(job_rhapsody_dir, "rhapsody2_red.py")
            chain_arg = chain_param if chain_param != ' ' else "' '"
            cmd_rhapsody = f"{_venv_python()} {job_rhapsody_script} {temp_pdb_dest} --chain {chain_arg}"
            job_storage.append_log(job_id, f"Command: {cmd_rhapsody}")
            returncode_c, out_c, err_c = self._run_and_stream_log(
                job_id, cmd_rhapsody, "  [rhapsody] ", "  [rhapsody stderr] ", cwd=job_rhapsody_dir, shell=True
            )

            if returncode_c != 0:
                raise RuntimeError(f"Rhapsody failed (rc={returncode_c}): {err_c}")

            predictions_file = os.path.join(job_rhapsody_dir, "predictions.txt")
            if not os.path.exists(predictions_file):
                raise FileNotFoundError("Rhapsody did not produce predictions.txt")

                                                                  
            shutil.copy2(predictions_file, os.path.join(outputs_dir, "predictions.txt"))
            shutil.copy2(temp_pdb_dest, os.path.join(outputs_dir, f"{pdb_stem}.pdb"))
            shutil.copy2(temp_seqmsa, os.path.join(outputs_dir, f"{pdb_stem}.seqmsa"))
            for name in [
                "saturation_mutagenesis_psic.tsv", "saturation_mutagenesis_shannon.tsv",
                "saturation_mutagenesis_dyn_selected21.tsv", "saturation_mutagenesis_rsa_blosum.tsv",
                "saturation_mutagenesis_red.tsv",
            ]:
                src = os.path.join(job_rhapsody_dir, name)
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(outputs_dir, name))
            for fname in os.listdir(job_rhapsody_dir):
                if fname.startswith("heatmap_") and fname.endswith(".png"):
                    shutil.copy2(os.path.join(job_rhapsody_dir, fname), os.path.join(outputs_dir, fname))
            for fname in os.listdir(job_rhapsody_dir):
                if fname.lower().endswith(".pdb") and "orinum_bfac" in fname.lower():
                    shutil.copy2(
                        os.path.join(job_rhapsody_dir, fname),
                        os.path.join(outputs_dir, fname),
                    )

            job_storage.update_job_status(job_id, "completed", "Predictions generated successfully.")
            job_storage.append_log(job_id, "Done: predictions.txt ready")

        except Exception as e:
            log_with_context(logger, logging.ERROR, f"process_custom_pdb_diamond failed: {e}", job_id=job_id)
            job_storage.append_log(job_id, "")
            job_storage.append_log(job_id, "========== FAILED ==========")
            job_storage.append_log(job_id, str(e))
            for line in traceback.format_exc().strip().splitlines():
                job_storage.append_log(job_id, f"  {line}")
            job_storage.update_job_status(job_id, "failed", "Analysis failed. See details below.", str(e))
        finally:
            if os.path.exists(uploaded_pdb_path):
                try:
                    os.remove(uploaded_pdb_path)
                except Exception:
                    pass

    def process_custom_pdb(self, job_id: str, uploaded_pdb_path: str, uniprot_id: str, email: str, start: int = None, end: int = None, chain: str = 'A'):
        """Background processing function for custom PDB"""
        try:
            job_storage.append_log(job_id, "Starting custom PDB processing job")
            job_storage.append_log(job_id, f"Using chain: {chain}")
            log_with_context(
                logger, logging.INFO,
                f"Starting custom PDB processing job",
                job_id=job_id,
                uniprot_id=uniprot_id,
                email=email,
                chain=chain,
                uploaded_file=uploaded_pdb_path,
                file_size=os.path.getsize(uploaded_pdb_path) if os.path.exists(uploaded_pdb_path) else 0
            )
            
                               
                                         
            job_root = os.path.join(config.DATA_ROOT, "jobs", job_id)
            outputs_dir = os.path.join(job_root, "outputs")
            work_dir = os.path.join(job_root, "work")
            os.makedirs(outputs_dir, exist_ok=True)
            os.makedirs(work_dir, exist_ok=True)
            job_storage.set_job_outputs_dir(job_id, outputs_dir)
            
                                                             
            job_rhapsody_dir = os.path.join(job_root, "code_run")
            job_storage.append_log(job_id, f"Creating job-specific rhapsody directory: {job_rhapsody_dir}")
            log_with_context(
                logger, logging.INFO,
                f"Creating job-specific rhapsody directory",
                job_id=job_id,
                uniprot_id=uniprot_id,
                source_dir=self.RHAPSODY_DIR,
                dest_dir=job_rhapsody_dir
            )
            
            if os.path.exists(job_rhapsody_dir):
                shutil.rmtree(job_rhapsody_dir)
            shutil.copytree(self.RHAPSODY_DIR, job_rhapsody_dir)
            job_storage.append_log(job_id, f"Created job-specific rhapsody directory")
            
                                                                                        
                                                                                      
            job_rhapsody_script_path = os.path.join(job_rhapsody_dir, "rhapsody2_red.py")
            if os.path.exists(job_rhapsody_script_path):
                with open(job_rhapsody_script_path, 'r') as f:
                    script_content = f.read()
                
                                                                  
                if '--chain' not in script_content:
                                                                    
                    script_content = script_content.replace(
                        'def main(pdb_file):',
                        'def main(pdb_file, chain=\'A\'):'
                    )
                                                                 
                                                                                                             
                                                                                 
                                                                                                   
                                                                                  
                    script_content = script_content.replace(
                        '-o saturation_mutagenesis_dyn.tsv")',
                        '-o saturation_mutagenesis_dyn.tsv --chain {chain}")'
                    )
                                                            
                    old_main_pattern = r'if __name__ == "__main__":\s+if len\(sys\.argv\) != 2:.*?main\(sys\.argv\[1\]\)'
                    new_main_block = '''if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description='Run Rhapsody pipeline on PDB file')
    parser.add_argument('pdb_file', help='Path to PDB file')
    parser.add_argument('--chain', default='A', help='Chain identifier (default: A)')
    args = parser.parse_args()
    main(args.pdb_file, args.chain)'''
                    script_content = re.sub(old_main_pattern, new_main_block, script_content, flags=re.DOTALL)
                    
                    with open(job_rhapsody_script_path, 'w') as f:
                        f.write(script_content)
                    job_storage.append_log(job_id, f"Modified rhapsody2_red.py to accept chain parameter")
            
                                                                          
                                                                                             
            lib_subdirs = [
                "MSA", "GNM", "ANM", "MSF", "PRS", "MeanCorr", "Hinge",
                "blast", "PSIC", "Shannon/gaps", "Shannon/nogaps", "Stride"
            ]
            for subdir in lib_subdirs:
                lib_dir = os.path.join(job_rhapsody_dir, "lib", subdir)
                os.makedirs(lib_dir, exist_ok=True)
            
            job_msa_dir = os.path.join(job_rhapsody_dir, "lib", "MSA")
            
                                                        
            job_rhapsody_script = os.path.join(job_rhapsody_dir, "rhapsody2_red.py")

            job_storage.update_job_status(job_id, "processing", "Preparing alignments...")
            job_storage.append_log(job_id, "[1/2] Running alignment to create temp PDB/MSA…")
            
                                                                    
            fragment_result = self._select_best_fragment(uniprot_id, uploaded_pdb_path, job_id)
            if fragment_result is None:
                error_msg = f"No fragments found for UniProt ID: {uniprot_id}"
                log_with_context(logger, logging.ERROR, error_msg, job_id=job_id, uniprot_id=uniprot_id)
                raise FileNotFoundError(error_msg)
            
            fragment_name, original_pdb, original_msa = fragment_result
            job_storage.append_log(job_id, f"Using fragment: {fragment_name}")
            
            log_with_context(
                logger, logging.INFO,
                f"Validating required files for processing",
                job_id=job_id,
                uniprot_id=uniprot_id,
                original_pdb=original_pdb,
                original_msa=original_msa,
                pdb_exists=os.path.exists(original_pdb),
                msa_exists=os.path.exists(original_msa)
            )
            
            if not os.path.exists(original_pdb):
                error_msg = f"Original PDB file not found: {original_pdb}"
                log_with_context(logger, logging.ERROR, error_msg, job_id=job_id, uniprot_id=uniprot_id)
                raise FileNotFoundError(error_msg)
            if not os.path.exists(original_msa):
                error_msg = f"Original MSA file not found: {original_msa}"
                log_with_context(logger, logging.ERROR, error_msg, job_id=job_id, uniprot_id=uniprot_id)
                raise FileNotFoundError(error_msg)
            
            log_with_context(logger, logging.INFO, f"All required files validated successfully", job_id=job_id, uniprot_id=uniprot_id)

                                                
            job_storage.update_job_status(job_id, "processing", "Running sequence alignment...")
                                                                                 
            temp_seqmsa_path = os.path.join(job_msa_dir, f"{uniprot_id}_temp.seqmsa")
            chain_param = chain if chain else "A"
            cmd1 = (
                f"python3 {self.COMMON_RESIDUES_SCRIPT} {original_pdb} {uploaded_pdb_path} "
                f"--msa_path {original_msa} --msa_out {temp_seqmsa_path} "
                f"--partial-chain {shlex.quote(chain_param)}"
            )
            
            job_storage.append_log(job_id, f"[Step 1/2] Running sequence alignment...")
            
            log_with_context(
                logger, logging.INFO,
                f"Starting common_residues_msa.py execution",
                job_id=job_id,
                uniprot_id=uniprot_id,
                command=cmd1,
                working_dir=work_dir,
                temp_seqmsa_path=temp_seqmsa_path
            )
            job_storage.append_log(job_id, f"Command: {cmd1}")
            job_storage.append_log(job_id, f"Working directory: {work_dir}")
            job_storage.append_log(job_id, f"Output MSA will be saved to: {temp_seqmsa_path}")
            
            start_time = datetime.now()
            result1 = subprocess.run(cmd1, shell=True, capture_output=True, text=True, cwd=work_dir)
            execution_time = (datetime.now() - start_time).total_seconds()
            
                                   
            if result1.stdout:
                for line in result1.stdout.strip().split('\n'):
                    if line.strip():
                        job_storage.append_log(job_id, f"  > {line}")
            if result1.stderr:
                for line in result1.stderr.strip().split('\n'):
                    if line.strip():
                        job_storage.append_log(job_id, f"  ! {line}")
            
            job_storage.append_log(job_id, f"✓ Alignment finished in {execution_time:.1f}s (return code: {result1.returncode})")
            
            if result1.returncode != 0:
                log_with_context(
                    logger, logging.ERROR,
                    f"common_residues_msa.py execution failed",
                    job_id=job_id,
                    uniprot_id=uniprot_id,
                    return_code=result1.returncode,
                    stderr=result1.stderr,
                    stdout=result1.stdout,
                    execution_time=execution_time
                )
                raise RuntimeError(f"common_residues_msa.py failed: {result1.stderr}")
            
            log_with_context(
                logger, logging.INFO,
                f"common_residues_msa.py execution completed successfully",
                job_id=job_id,
                uniprot_id=uniprot_id,
                return_code=result1.returncode,
                stdout_length=len(result1.stdout),
                execution_time=execution_time
            )
            
                                                                                         
            temp_pdb_source = os.path.join(work_dir, "temp_validate_band.pdb")
            temp_pdb_dest = os.path.join(job_rhapsody_dir, f"{uniprot_id}_temp.pdb")
            temp_seqmsa = os.path.join(job_msa_dir, f"{uniprot_id}_temp.seqmsa")
            
            log_with_context(
                logger, logging.INFO,
                f"Validating temporary files created by common_residues_msa.py",
                job_id=job_id,
                uniprot_id=uniprot_id,
                temp_pdb_source=temp_pdb_source,
                temp_pdb_dest=temp_pdb_dest,
                temp_seqmsa=temp_seqmsa,
                pdb_source_exists=os.path.exists(temp_pdb_source),
                seqmsa_exists=os.path.exists(temp_seqmsa)
            )
            
            if not os.path.exists(temp_pdb_source):
                error_msg = f"Temp PDB not created by script: {temp_pdb_source}"
                log_with_context(logger, logging.ERROR, error_msg, job_id=job_id, uniprot_id=uniprot_id)
                job_storage.append_log(job_id, error_msg)
                raise FileNotFoundError(error_msg)
            if not os.path.exists(temp_seqmsa):
                error_msg = f"Temp MSA not created: {temp_seqmsa}"
                log_with_context(logger, logging.ERROR, error_msg, job_id=job_id, uniprot_id=uniprot_id)
                job_storage.append_log(job_id, error_msg)
                raise FileNotFoundError(error_msg)

                                        
            temp_pdb_size = os.path.getsize(temp_pdb_source) if os.path.exists(temp_pdb_source) else 0
            temp_msa_size = os.path.getsize(temp_seqmsa) if os.path.exists(temp_seqmsa) else 0
            if temp_pdb_size == 0 or temp_msa_size == 0:
                log_with_context(
                    logger, logging.ERROR,
                    "Alignment outputs are empty",
                    job_id=job_id,
                    uniprot_id=uniprot_id,
                    temp_pdb_size=temp_pdb_size,
                    temp_msa_size=temp_msa_size,
                    alignment_stdout=result1.stdout,
                    alignment_stderr=result1.stderr
                )
                job_storage.append_log(job_id, f"Alignment outputs empty (pdb={temp_pdb_size}B msa={temp_msa_size}B)")
                raise RuntimeError(
                    f"Alignment produced empty files (PDB bytes={temp_pdb_size}, MSA bytes={temp_msa_size}). "
                    f"Check input chains and uploaded PDB content."
                )
            
                                                        
            log_with_context(
                logger, logging.INFO,
                f"Moving temporary PDB file to destination",
                job_id=job_id,
                uniprot_id=uniprot_id,
                source=temp_pdb_source,
                destination=temp_pdb_dest,
                source_size=os.path.getsize(temp_pdb_source)
            )
            
            shutil.move(temp_pdb_source, temp_pdb_dest)
            job_storage.append_log(job_id, f"Moved temp PDB to {temp_pdb_dest}")
            job_storage.append_log(job_id, f"MSA file already in place at {temp_seqmsa}")

                                                                                                     
                                                                                         
            chains_in_aligned = self.parse_pdb_chains(temp_pdb_dest)
            if len(chains_in_aligned) == 1:
                rhapsody_chain = chains_in_aligned[0]
                if (chain or "").strip() and (chain or "").strip() != (rhapsody_chain or "").strip():
                    job_storage.append_log(
                        job_id,
                        f"Using AlphaFold chain {rhapsody_chain!r} for Rhapsody "
                        f"(uploaded structure chain was {(chain or '').strip()!r}).",
                    )
            else:
                rhapsody_chain = chain if chain else "A"

                                                            
            try:
                aligned_copy = os.path.join(outputs_dir, f"{uniprot_id}_temp.pdb")
                os.replace(temp_pdb_dest, temp_pdb_dest)                               
                shutil.copy2(temp_pdb_dest, aligned_copy)
                if os.path.exists(temp_seqmsa):
                    shutil.copy2(temp_seqmsa, os.path.join(outputs_dir, f"{uniprot_id}_temp.seqmsa"))
            except Exception:
                pass
            
            log_with_context(
                logger, logging.INFO,
                f"Temporary files prepared successfully for rhapsody processing",
                job_id=job_id,
                uniprot_id=uniprot_id,
                temp_pdb_dest=temp_pdb_dest,
                temp_seqmsa=temp_seqmsa,
                final_pdb_size=os.path.getsize(temp_pdb_dest),
                final_seqmsa_size=os.path.getsize(temp_seqmsa)
            )
            
                                                                      
            job_storage.update_job_status(job_id, "processing", "Generating predictions...")
            job_storage.append_log(job_id, "[2/2] Running Rhapsody pipeline…")
            job_storage.append_log(job_id, "This step will run multiple scripts: dyn_saturation.py → psic_saturation.py → shannon_saturation.py → rsa_blosum_saturation.py → predict_red.py → heatmap_withavg.py → replace_bfactor.py")
            
            log_with_context(
                logger, logging.INFO,
                f"Starting rhapsody2_red.py pipeline execution",
                job_id=job_id,
                uniprot_id=uniprot_id,
                working_directory=job_rhapsody_dir,
                input_pdb=temp_pdb_dest,
                input_pdb_size=os.path.getsize(temp_pdb_dest)
            )
            
                                       
            if not os.path.exists(temp_pdb_dest):
                error_msg = f"Input PDB file not found: {temp_pdb_dest}"
                log_with_context(logger, logging.ERROR, error_msg, job_id=job_id, uniprot_id=uniprot_id)
                raise FileNotFoundError(error_msg)
            
                                                                            
            chain_param = rhapsody_chain if rhapsody_chain else "A"
            if chain_param == " ":
                chain_param = "' '"
            cmd2 = f"{_venv_python()} {job_rhapsody_script} {temp_pdb_dest} --chain {chain_param}"
            job_storage.append_log(job_id, f"Running rhapsody pipeline with chain: {rhapsody_chain}")
            
            job_storage.append_log(job_id, f"Command: {cmd2}")
            job_storage.append_log(job_id, f"Working directory: {job_rhapsody_dir}")
            job_storage.append_log(job_id, "🚀 Starting Rhapsody pipeline execution...")
            
            log_with_context(
                logger, logging.INFO,
                f"🚀 STARTING RHAPSODY PIPELINE - Executing rhapsody2_red.py - This will run multiple Python scripts: dyn_saturation.py, psic_saturation.py, shannon_saturation.py, rsa_blosum_saturation.py, predict_red.py, heatmap_withavg.py, replace_bfactor.py",
                job_id=job_id,
                uniprot_id=uniprot_id,
                command=cmd2,
                working_dir=job_rhapsody_dir
            )
            
            start_time = datetime.now()
            result2 = subprocess.run(cmd2, shell=True, capture_output=True, text=True, cwd=job_rhapsody_dir)
            execution_time = (datetime.now() - start_time).total_seconds()
            
                                                                      
            if result2.stdout:
                lines = result2.stdout.strip().split('\n')
                for line in lines[-50:]:                 
                    if line.strip():
                        job_storage.append_log(job_id, f"  > {line}")
            if result2.stderr:
                lines = result2.stderr.strip().split('\n')
                for line in lines[-50:]:                 
                    if line.strip():
                        job_storage.append_log(job_id, f"  ! {line}")
            
            job_storage.append_log(job_id, f"✓ Rhapsody pipeline finished in {execution_time:.1f}s (return code: {result2.returncode})")
            
                                          
            log_with_context(
                logger, logging.DEBUG,
                f"rhapsody2_red.py execution output",
                job_id=job_id,
                uniprot_id=uniprot_id,
                stdout=result2.stdout,
                stderr=result2.stderr,
                return_code=result2.returncode,
                execution_time=execution_time
            )
            
            if result2.returncode != 0:
                log_with_context(
                    logger, logging.ERROR,
                    f"rhapsody2_red.py execution failed",
                    job_id=job_id,
                    uniprot_id=uniprot_id,
                    return_code=result2.returncode,
                    stderr=result2.stderr,
                    stdout=result2.stdout,
                    execution_time=execution_time
                )
                job_storage.append_log(job_id, f"Rhapsody failed: rc={result2.returncode}")
                raise RuntimeError(f"rhapsody2_red.py failed with return code {result2.returncode}: {result2.stderr}")
            
            log_with_context(
                logger, logging.INFO,
                f"✅ RHAPSODY PIPELINE COMPLETED - All Python scripts executed successfully - Scripts executed: dyn_saturation.py → psic_saturation.py → shannon_saturation.py → rsa_blosum_saturation.py → predict_red.py → heatmap_withavg.py → replace_bfactor.py",
                job_id=job_id,
                uniprot_id=uniprot_id,
                return_code=result2.returncode,
                stdout_length=len(result2.stdout),
                execution_time=execution_time
            )
            
                                                                                              
            
            expected_files = [
                "predictions.txt"
            ]
            
            log_with_context(
                logger, logging.INFO,
                f"Validating output files from rhapsody2_red.py",
                job_id=job_id,
                uniprot_id=uniprot_id,
                expected_files=expected_files,
                working_dir=job_rhapsody_dir
            )
            
            missing_files = []
            file_info = {}
            for filename in expected_files:
                filepath = os.path.join(job_rhapsody_dir, filename)
                if os.path.exists(filepath):
                    size = os.path.getsize(filepath)
                    file_info[filename] = {"exists": True, "size": size}
                    log_with_context(
                        logger, logging.DEBUG,
                        f"Output file validated",
                        job_id=job_id,
                        uniprot_id=uniprot_id,
                        filename=filename,
                        filepath=filepath,
                        size=size
                    )
                else:
                    file_info[filename] = {"exists": False, "size": 0}
                    missing_files.append(filename)
                    log_with_context(
                        logger, logging.WARNING,
                        f"Expected output file missing",
                        job_id=job_id,
                        uniprot_id=uniprot_id,
                        filename=filename,
                        filepath=filepath
                    )
            
            if missing_files:
                error_msg = f"Missing required files: {', '.join(missing_files)}"
                log_with_context(
                    logger, logging.ERROR,
                    f"Output file validation failed",
                    job_id=job_id,
                    uniprot_id=uniprot_id,
                    missing_files=missing_files,
                    file_info=file_info
                )
                raise FileNotFoundError(error_msg)
            
            predictions_file = os.path.join(job_rhapsody_dir, "predictions.txt")
            log_with_context(
                logger, logging.INFO,
                f"🎯 FINAL OUTPUT GENERATED - predictions.txt created successfully - predictions.txt contains pathogenicity predictions for all residues. Intermediate files were cleaned up by rhapsody2_red.py.",
                job_id=job_id,
                uniprot_id=uniprot_id,
                predictions_file=predictions_file,
                predictions_size=os.path.getsize(predictions_file),
                file_info=file_info
            )

                                                         
            try:
                shutil.copy2(predictions_file, os.path.join(outputs_dir, "predictions.txt"))
                                               
                for name in [
                    "saturation_mutagenesis_psic.tsv",
                    "saturation_mutagenesis_shannon.tsv",
                    "saturation_mutagenesis_dyn_selected21.tsv",
                    "saturation_mutagenesis_rsa_blosum.tsv",
                    "saturation_mutagenesis_red.tsv",
                ]:
                    src = os.path.join(job_rhapsody_dir, name)
                    if os.path.exists(src):
                        shutil.copy2(src, os.path.join(outputs_dir, name))
                          
                for fname in os.listdir(job_rhapsody_dir):
                    if fname.startswith("heatmap_") and fname.endswith(".png"):
                        shutil.copy2(os.path.join(job_rhapsody_dir, fname), os.path.join(outputs_dir, fname))
                for fname in os.listdir(job_rhapsody_dir):
                    if fname.lower().endswith(".pdb") and "orinum_bfac" in fname.lower():
                        shutil.copy2(
                            os.path.join(job_rhapsody_dir, fname),
                            os.path.join(outputs_dir, fname),
                        )
            except Exception:
                pass
            
                                                                         
            job_storage.update_job_status(job_id, "completed", "Predictions generated successfully.")
            job_storage.append_log(job_id, "Done: predictions.txt ready")
            return
            
            log_with_context(
                logger, logging.INFO,
                f"Custom PDB processing job completed successfully",
                job_id=job_id,
                uniprot_id=uniprot_id,
                email=email,
                total_files_created=len([f for f in file_info.values() if f["exists"]]),
                predictions_file_size=os.path.getsize(predictions_file)
            )
            
        except Exception as e:
                                         
            job_storage.update_job_status(job_id, "failed", "Analysis failed. See details below.", str(e))
            
            log_with_context(
                logger, logging.ERROR,
                f"Custom PDB processing job failed",
                job_id=job_id,
                uniprot_id=uniprot_id,
                email=email,
                error_type=type(e).__name__,
                error_message=str(e),
                exc_info=True
            )
            
        finally:
                                    
            if os.path.exists(uploaded_pdb_path):
                try:
                    os.remove(uploaded_pdb_path)
                    log_with_context(
                        logger, logging.INFO,
                        f"Cleaned up uploaded file",
                        job_id=job_id,
                        uniprot_id=uniprot_id,
                        uploaded_file=uploaded_pdb_path
                    )
                except Exception as cleanup_error:
                    log_with_context(
                        logger, logging.WARNING,
                        f"Failed to clean up uploaded file",
                        job_id=job_id,
                        uniprot_id=uniprot_id,
                        uploaded_file=uploaded_pdb_path,
                        cleanup_error=str(cleanup_error)
                    )
                                                                                                    
            try:
                job_root = os.path.join(config.DATA_ROOT, "jobs", job_id)
                job_rhapsody_dir = os.path.join(job_root, "code_run")
                if os.path.exists(job_rhapsody_dir):
                    shutil.rmtree(job_rhapsody_dir)
                    log_with_context(
                        logger, logging.INFO,
                        f"Cleaned up job-specific rhapsody directory",
                        job_id=job_id,
                        uniprot_id=uniprot_id,
                        rhapsody_dir=job_rhapsody_dir
                    )
            except Exception as cleanup_error:
                log_with_context(
                    logger, logging.WARNING,
                    f"Failed to clean up job-specific rhapsody directory",
                    job_id=job_id,
                    uniprot_id=uniprot_id,
                    cleanup_error=str(cleanup_error)
                )
                                            
                                                        

                                                           
processing_service = ProcessingService()
