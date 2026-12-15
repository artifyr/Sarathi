import time
import sys

def print_time_loop():
    """Print current system time every 2 seconds for 3 times"""
    print("=" * 40)
    print("TIME CHECK SCHEDULE INITIATED")
    print("=" * 40)
    
    for i in range(3):
        current_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        print(f"Run #{i + 1}: {current_time}")
        print("-" * 40)
        
        if i < 2:
            time.sleep(2)
    
    print("=" * 40)
    print("SCHEDULE COMPLETED")
    print("=" * 40)

if __name__ == "__main__":
    print_time_loop()
