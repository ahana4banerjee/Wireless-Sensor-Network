import os
import sys

# Setup paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", ".."))
sys.path.append(PROJECT_ROOT)
sys.path.append(os.path.join(PROJECT_ROOT, "src"))

from src.api.database import sync_engine
from src.db.migrate_csv import run_migration
from src.utils.digital_twin_manager import twin_manager
from src.ml.training_manager import retrain_models

def main():
    print("==================================================")
    print("      WSN DATABASE SEEDING ENGINE                 ")
    print("==================================================")
    
    # Truncate tables for a clean seed environment
    from sqlalchemy import text
    try:
        with sync_engine.begin() as conn:
            conn.execute(text("""
                TRUNCATE TABLE telemetry, digital_twins, alerts, model_registry, 
                               training_runs, model_metrics, predictions_history 
                RESTART IDENTITY CASCADE;
            """))
            print("Successfully truncated database tables for a clean seed.")
    except Exception as e:
        print(f"Error truncating tables: {e}")
        sys.exit(1)
        
    # Step 1: Migrate historical telemetry
    print("\n--- Step 1: Migrating Historical Telemetry CSV ---")
    run_migration()
    
    # Step 2: Scaffold Digital Twins
    print("\n--- Step 2: Seeding Digital Twins ---")
    twin_manager._scaffold_from_registry()
    print("Scaffolding complete.")
    
    # Step 3: Run Bootstrap Retraining to seed Models and Predictions
    print("\n--- Step 3: Seeding ML Models, Run Histories & Predictions ---")
    print("Running bootstrap retraining pipeline. Please wait, this may take a few seconds...")
    success = retrain_models(bootstrap=True)
    if success:
        print("ML Models retraining and predictions seeding completed successfully!")
    else:
        print("Warning: ML Models bootstrap retraining failed.")
        
    print("\n==================================================")
    print("      DATABASE SEEDING COMPLETED SUCCESSFULLY!    ")
    print("==================================================")

if __name__ == "__main__":
    main()
