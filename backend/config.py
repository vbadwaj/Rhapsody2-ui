import os
from typing import List

class Config:
    """Application configuration from environment variables"""
    
                  
    COMMON_RESIDUES_SCRIPT = os.getenv("COMMON_RESIDUES_SCRIPT", "")
    RHAPSODY_SCRIPT = os.getenv("RHAPSODY_SCRIPT", "")
    RHAPSODY_DIR = os.getenv("RHAPSODY_DIR", "")
    PDB_LIB_DIR = os.getenv("PDB_LIB_DIR", "")
    MSA_LIB_DIR = os.getenv("MSA_LIB_DIR", "")

                                                                      
    DIAMOND_BIN = os.getenv("DIAMOND_BIN", "")
    DIAMOND_DB = os.getenv("DIAMOND_DB", "")
    PDB_TO_FASTA_SCRIPT = os.getenv("PDB_TO_FASTA_SCRIPT", "")
    DIAMOND_TO_SEQMSA_SCRIPT = os.getenv("DIAMOND_TO_SEQMSA_SCRIPT", "")
    DIAMOND_THREADS = int(os.getenv("DIAMOND_THREADS", ""))
                                                                                                
    DIAMOND_MAX_CONCURRENT = int(os.getenv("DIAMOND_MAX_CONCURRENT", ""))

                                                                               
                                                                             
                                                                             
                                                                      
    DIAMOND_BATCH_ENABLED = os.getenv("DIAMOND_BATCH_ENABLED", "").lower() == "true"
    DIAMOND_BATCH_CRON = os.getenv("DIAMOND_BATCH_CRON", "")                          
    DIAMOND_BATCH_CLEANUP_CRON = os.getenv("DIAMOND_BATCH_CLEANUP_CRON", "")
    DIAMOND_BATCH_TTL_HOURS = int(os.getenv("DIAMOND_BATCH_TTL_HOURS", ""))
    DIAMOND_BATCH_REDIS_KEY = os.getenv("DIAMOND_BATCH_REDIS_KEY", "")
    DIAMOND_BATCH_STAGING_DIR = os.getenv(
        "DIAMOND_BATCH_STAGING_DIR",
        "",                                                      
    )

                                                                                                     
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost/0")

                                                                                                          
    CELERY_PREFETCH_MULTIPLIER = int(os.getenv("CELERY_PREFETCH_MULTIPLIER", ""))
    CELERY_WORKER_MAX_TASKS_PER_CHILD = int(os.getenv("CELERY_WORKER_MAX_TASKS_PER_CHILD", ""))

                                                                                         
    LOCAL_UNIPROT_DB = os.getenv("LOCAL_UNIPROT_DB", "")
    
                   
    FRAGMENT_BASE_PATH = os.getenv("FRAGMENT_BASE_PATH", "")
    
                   
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "").split(",")
    CORS_CREDENTIALS = os.getenv("CORS_CREDENTIALS", "").lower() == "true"
    CORS_METHODS = os.getenv("CORS_METHODS", "").split(",")
    CORS_HEADERS = os.getenv("CORS_HEADERS", "").split(",")

                                     
    DATA_ROOT = os.getenv("DATA_ROOT", os.path.join(os.getcwd(), "data"))

                                                                        
    METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")

                                                                                                                
    BULK_PREDICTIONS_TAR = os.getenv(
        "BULK_PREDICTIONS_TAR",
        "/path/to/rhapsody2",
    )

                                                                          
    MAX_RHAPSODY_ACTIVE_PER_IP = int(os.getenv("MAX_RHAPSODY_ACTIVE_PER_IP", ""))
    MAX_DIAMOND_ACTIVE_PER_IP = int(os.getenv("MAX_DIAMOND_ACTIVE_PER_IP", ""))
    
    @classmethod
    def validate(cls) -> None:
        """Validate configuration. 
        
        For cloud deployment, some paths may be optional (e.g., if certain features
        aren't available). Only DATA_ROOT is strictly required.
        """
                                                                
        try:
            os.makedirs(os.path.join(cls.DATA_ROOT, "jobs"), exist_ok=True)
            os.makedirs(os.path.join(cls.DATA_ROOT, "metrics"), exist_ok=True)
        except Exception as e:
            raise RuntimeError(f"Failed to create DATA_ROOT '{cls.DATA_ROOT}': {e}")
        
                                                                    
                                                                             
        optional_paths = {
            "COMMON_RESIDUES_SCRIPT": cls.COMMON_RESIDUES_SCRIPT,
            "RHAPSODY_SCRIPT": cls.RHAPSODY_SCRIPT,
            "RHAPSODY_DIR": cls.RHAPSODY_DIR,
            "PDB_LIB_DIR": cls.PDB_LIB_DIR,
            "MSA_LIB_DIR": cls.MSA_LIB_DIR,
            "FRAGMENT_BASE_PATH": cls.FRAGMENT_BASE_PATH,
            "BULK_PREDICTIONS_TAR": cls.BULK_PREDICTIONS_TAR,
            "DIAMOND_DB": cls.DIAMOND_DB,
            "PDB_TO_FASTA_SCRIPT": cls.PDB_TO_FASTA_SCRIPT,
            "DIAMOND_TO_SEQMSA_SCRIPT": cls.DIAMOND_TO_SEQMSA_SCRIPT,
        }
        
        missing_paths = []
        for name, path in optional_paths.items():
            if path and not os.path.exists(path):
                missing_paths.append(f"{name}={path}")
        
        if missing_paths:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(
                f"Optional paths not found (some features may be unavailable): "
                f"{', '.join(missing_paths)}"
            )

                        
config = Config()
