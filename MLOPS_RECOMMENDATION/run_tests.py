#!/usr/bin/env python3
"""
Run existing pytest tests for the pipeline

This script runs the existing test suite and provides a summary.
"""

import subprocess
import sys
from pathlib import Path

def run_pytest_tests():
    """Run the existing pytest test suite"""
    print("=" * 60)
    print("RUNNING EXISTING PYTEST TEST SUITE")
    print("=" * 60)
    
    try:
        # Run pytest with verbose output
        result = subprocess.run([
            sys.executable, '-m', 'pytest', 
            'tests/', 
            '-v', 
            '--tb=short',
            '--disable-warnings'
        ], capture_output=True, text=True, cwd=Path.cwd())
        
        print("STDOUT:")
        print(result.stdout)
        
        if result.stderr:
            print("\nSTDERR:")
            print(result.stderr)
        
        print(f"\nReturn code: {result.returncode}")
        
        if result.returncode == 0:
            print("✅ All pytest tests passed!")
        else:
            print("❌ Some pytest tests failed!")
        
        return result.returncode == 0
        
    except Exception as e:
        print(f"❌ Error running pytest: {e}")
        return False

def run_specific_test_files():
    """Run specific test files individually"""
    test_files = [
        'tests/test_data_processing.py',
        'tests/test_models.py', 
        'tests/test_serving.py'
    ]
    
    print("\n" + "=" * 60)
    print("RUNNING INDIVIDUAL TEST FILES")
    print("=" * 60)
    
    results = {}
    
    for test_file in test_files:
        if Path(test_file).exists():
            print(f"\nRunning {test_file}...")
            try:
                result = subprocess.run([
                    sys.executable, '-m', 'pytest', 
                    test_file, 
                    '-v',
                    '--tb=short',
                    '--disable-warnings'
                ], capture_output=True, text=True, cwd=Path.cwd())
                
                results[test_file] = result.returncode == 0
                
                if result.returncode == 0:
                    print(f"✅ {test_file} passed")
                else:
                    print(f"❌ {test_file} failed")
                    print("STDOUT:", result.stdout)
                    if result.stderr:
                        print("STDERR:", result.stderr)
                        
            except Exception as e:
                print(f"❌ Error running {test_file}: {e}")
                results[test_file] = False
        else:
            print(f"⚠️  {test_file} not found")
            results[test_file] = False
    
    return results

def main():
    """Main function"""
    print("Movie Recommendation Pipeline - Test Runner")
    print("=" * 60)
    
    # Run smoke test first
    print("1. Running smoke test...")
    try:
        smoke_result = subprocess.run([sys.executable, 'smoke_test.py'], 
                                    capture_output=True, text=True)
        print(smoke_result.stdout)
        if smoke_result.stderr:
            print("STDERR:", smoke_result.stderr)
        smoke_passed = smoke_result.returncode == 0
    except Exception as e:
        print(f"❌ Smoke test failed to run: {e}")
        smoke_passed = False
    
    # Run pytest tests
    print("\n2. Running pytest test suite...")
    pytest_passed = run_pytest_tests()
    
    # Run individual test files
    print("\n3. Running individual test files...")
    individual_results = run_specific_test_files()
    
    # Summary
    print("\n" + "=" * 60)
    print("FINAL SUMMARY")
    print("=" * 60)
    
    print(f"Smoke Test: {'✅ PASSED' if smoke_passed else '❌ FAILED'}")
    print(f"Pytest Suite: {'✅ PASSED' if pytest_passed else '❌ FAILED'}")
    
    print("\nIndividual Test Files:")
    for test_file, passed in individual_results.items():
        status = "✅ PASSED" if passed else "❌ FAILED"
        print(f"  {test_file}: {status}")
    
    # Overall result
    all_passed = smoke_passed and pytest_passed and all(individual_results.values())
    
    if all_passed:
        print("\n🎉 ALL TESTS PASSED! Pipeline is working correctly.")
        return 0
    else:
        print("\n⚠️  SOME TESTS FAILED. Check the output above for details.")
        return 1

if __name__ == "__main__":
    exit(main())
