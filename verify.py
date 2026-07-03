import sys
import importlib.metadata

def verify_setup():
    print("=" * 60)
    print("StudyMate AI - Google ADK 2.0 Environment Verification")
    print("=" * 60)
    print(f"Python Version: {sys.version}")

    try:
        adk_version = importlib.metadata.version("google-adk")
        print(f"Google ADK Version: {adk_version}")
    except importlib.metadata.PackageNotFoundError:
        print("Google ADK Version: Unknown (Package not found in metadata)")

    print("\nVerifying component imports...")
    
    components = [
        ("Workflow, node", "from google.adk.workflow import Workflow, node"),
        ("LlmAgent", "from google.adk.agents import LlmAgent"),
        ("Event", "from google.adk.events.event import Event"),
        ("RequestInput", "from google.adk.events.request_input import RequestInput"),
        ("Context", "from google.adk.agents.context import Context"),
        ("App", "from google.adk.apps import App"),
        ("InMemoryRunner", "from google.adk.runners import InMemoryRunner"),
    ]

    failed = False
    for name, stmt in components:
        try:
            exec(stmt)
            print(f"  [OK]  Imported {name}")
        except Exception as e:
            print(f"  [FAIL] Failed to import {name}: {e}")
            failed = True

    print("\nVerifying database setup...")
    try:
        from studymate_ai.database import init_db, User
        init_db()
        print("  [OK]  Database tables initialized successfully.")
    except Exception as e:
        print(f"  [FAIL] Failed to initialize database: {e}")
        failed = True

    print("=" * 60)
    if failed:
        print("Verification FAILED! Please check the installation.")
        sys.exit(1)
    else:
        print("Verification SUCCESSFUL! All core components & database imported successfully.")
        sys.exit(0)


if __name__ == "__main__":
    verify_setup()
