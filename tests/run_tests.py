# tests/run_tests.py
import sys
import os
import time
import subprocess
import requests

def wait_for_port(url, timeout=15):
    """Wait for a server port to become responsive."""
    start_time = time.time()
    while True:
        try:
            resp = requests.get(url, timeout=1)
            # Either 200 or other codes are fine, as long as it responds
            return True
        except requests.exceptions.RequestException:
            if time.time() - start_time > timeout:
                return False
            time.sleep(0.5)

def main():
    # 1. Paths and environment setup
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    sys.path.insert(0, project_root)
    
    # We will use the same python interpreter running this script
    python_bin = sys.executable
    print(f"Using Python interpreter: {python_bin}")
    print(f"Project root directory: {project_root}")
    
    backend_script = os.path.join(project_root, "tests", "e2e", "run_backend.py")
    frontend_script = os.path.join(project_root, "frontend", "app.py")
    
    # Clean up any potential SQLite DB lock by ensuring we have a fresh state
    db_file = os.path.join(project_root, "backend", "emews.db")
    if os.path.exists(db_file):
        print(f"Pre-test check: SQLite database found at {db_file}")

    backend_proc = None
    frontend_proc = None
    exit_code = 1
    
    # Log files for subprocesses
    backend_log_path = os.path.join(project_root, "tests", "backend_test.log")
    frontend_log_path = os.path.join(project_root, "tests", "frontend_test.log")
    
    backend_log = open(backend_log_path, "w", encoding="utf-8")
    frontend_log = open(frontend_log_path, "w", encoding="utf-8")

    try:
        # 2. Start FastAPI Backend (port 8080)
        print("Launching Mocked FastAPI Backend on port 8080...")
        backend_proc = subprocess.Popen(
            [python_bin, "-u", backend_script],
            cwd=project_root,
            stdout=backend_log,
            stderr=backend_log
        )
        
        # 3. Start Flask Frontend (port 5000)
        print("Launching Flask Frontend on port 5000...")
        frontend_proc = subprocess.Popen(
            [python_bin, "-u", frontend_script, "5000"],
            cwd=project_root,
            stdout=frontend_log,
            stderr=frontend_log
        )
        
        # 4. Wait for servers to become active
        print("Waiting for backend (8080) to respond...")
        if not wait_for_port("http://127.0.0.1:8080/stats", timeout=90):
            print("ERROR: Backend did not start or respond in time.")
            backend_log.close()
            with open(backend_log_path, "r", encoding="utf-8") as f:
                print(f"Backend Log Content:\n{f.read()}")
            return 1
            
        print("Waiting for frontend (5000) to respond...")
        if not wait_for_port("http://127.0.0.1:5000/", timeout=45):
            print("ERROR: Frontend did not start or respond in time.")
            frontend_log.close()
            with open(frontend_log_path, "r", encoding="utf-8") as f:
                print(f"Frontend Log Content:\n{f.read()}")
            return 1
            
        print("Both servers are online! Running pytest E2E suite...")
        
        # 5. Run pytest E2E tests
        test_file = os.path.join(project_root, "tests", "e2e", "test_suite.py")
        # Run pytest inside subprocess so it runs in the correct environment
        pytest_proc = subprocess.run(
            [python_bin, "-m", "pytest", test_file, "-v", "-s"],
            cwd=project_root
        )
        exit_code = pytest_proc.returncode
        print(f"Pytest suite finished with exit code {exit_code}")
        
    except Exception as e:
        print(f"An unexpected error occurred during test execution: {e}")
        
    finally:
        # 6. Teardown processes
        print("Tearing down server processes...")
        if frontend_proc:
            print("Terminating Flask Frontend...")
            frontend_proc.terminate()
            try:
                frontend_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                frontend_proc.kill()
                
        if backend_proc:
            print("Terminating FastAPI Backend...")
            backend_proc.terminate()
            try:
                backend_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                backend_proc.kill()
                
        print("Teardown completed.")
        
        try:
            backend_log.close()
        except Exception:
            pass
        try:
            frontend_log.close()
        except Exception:
            pass
        
    return exit_code

if __name__ == "__main__":
    sys.exit(main())
