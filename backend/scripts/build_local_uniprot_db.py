                      
"""
Build a local Diamond database from all UniProt PDB structures in FRAGMENT_BASE_PATH.

Run once, and re-run whenever new results are added to FRAGMENT_BASE_PATH:
    python backend/scripts/build_local_uniprot_db.py

Outputs:
    LOCAL_DB_FASTA  — FASTA of all sequences (one per UniProt)
    LOCAL_UNIPROT_DB — Diamond .dmnd database for fast local similarity search

Environment variables (or edit defaults below):
    FRAGMENT_BASE_PATH, DIAMOND_BIN, LOCAL_DB_FASTA, LOCAL_UNIPROT_DB
"""
import os
import re
import subprocess
import sys

FRAGMENT_BASE_PATH = os.getenv("FRAGMENT_BASE_PATH", "/whale/vishal/rhapsody2_red_parallel_new/results")
DIAMOND_BIN        = os.getenv("DIAMOND_BIN", "diamond")
DATA_ROOT          = os.getenv("DATA_ROOT", "/whale/vishal/sat-mutagen-data")
OUTPUT_FASTA       = os.getenv("LOCAL_DB_FASTA", os.path.join(DATA_ROOT, "local_uniprot.fasta"))
OUTPUT_DB          = os.getenv("LOCAL_UNIPROT_DB", os.path.join(DATA_ROOT, "local_uniprot.dmnd"))

AA_NAMES = {
    'ALA': 'A', 'CYS': 'C', 'ASP': 'D', 'GLU': 'E', 'PHE': 'F', 'GLY': 'G', 'HIS': 'H',
    'ILE': 'I', 'LYS': 'K', 'LEU': 'L', 'MET': 'M', 'ASN': 'N', 'PRO': 'P', 'GLN': 'Q',
    'ARG': 'R', 'SER': 'S', 'THR': 'T', 'VAL': 'V', 'TRP': 'W', 'TYR': 'Y',
}

                                                  
FOLDER_RE = re.compile(r'^AF-([A-Z0-9]+)-F\d+-model_v4$')


def extract_sequence_from_pdb(pdb_path: str) -> str:
    """Extract amino acid sequence from CA ATOM lines (first model only)."""
    seen: set = set()
    seq = []
    in_first_model = True
    try:
        with open(pdb_path) as f:
            for line in f:
                if line.startswith("ENDMDL"):
                    in_first_model = False
                    continue
                if not in_first_model:
                    continue
                if line.startswith("ATOM  ") and len(line) > 26 and line[12:16].strip() == "CA":
                    resnum = line[22:27].strip()
                    resname = line[17:20].strip()
                    if resnum not in seen:
                        seen.add(resnum)
                        seq.append(AA_NAMES.get(resname, 'X'))
    except Exception as e:
        print(f"  Warning: could not read {pdb_path}: {e}")
    return ''.join(seq)


def main():
    if not os.path.isdir(FRAGMENT_BASE_PATH):
        print(f"ERROR: FRAGMENT_BASE_PATH not found: {FRAGMENT_BASE_PATH}")
        sys.exit(1)

    os.makedirs(os.path.dirname(OUTPUT_FASTA), exist_ok=True)

    print(f"Scanning {FRAGMENT_BASE_PATH} ...")
    entries = []

    for name in sorted(os.listdir(FRAGMENT_BASE_PATH)):
        m = FOLDER_RE.match(name)
        if not m:
            continue
        uniprot_id = m.group(1)
        folder = os.path.join(FRAGMENT_BASE_PATH, name)
        if not os.path.isdir(folder):
            continue

                                                        
        pdb_path = os.path.join(folder, f"{name}.pdb")
        if not os.path.isfile(pdb_path):
                                      
            candidates = [f for f in os.listdir(folder) if f.endswith(".pdb") and "orinum" not in f]
            if not candidates:
                continue
            pdb_path = os.path.join(folder, candidates[0])

        seq = extract_sequence_from_pdb(pdb_path)
        if len(seq) >= 10:
            entries.append((uniprot_id, seq))

    print(f"Found {len(entries)} UniProt sequences.")

                 
    with open(OUTPUT_FASTA, 'w') as f:
        for uniprot_id, seq in entries:
            f.write(f">{uniprot_id}\n{seq}\n")
    print(f"FASTA written to {OUTPUT_FASTA}")

                            
    db_prefix = OUTPUT_DB.replace('.dmnd', '')
    cmd = [DIAMOND_BIN, "makedb", "--in", OUTPUT_FASTA, "--db", db_prefix, "--threads", "8"]
    print(f"Building Diamond database: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR building Diamond database:\n{result.stderr}")
        sys.exit(1)

    print(f"Diamond database built: {OUTPUT_DB}")
    print("Done. Add to .env.backend:")
    print(f"  LOCAL_UNIPROT_DB={OUTPUT_DB}")


if __name__ == "__main__":
    main()
