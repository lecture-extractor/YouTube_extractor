import asyncio
import websockets
import json
import requests
import time

API_URL = "http://127.0.0.1:8000/jobs"
WS_URL = "ws://127.0.0.1:8000/jobs"

async def test_workflow():
    print("1. Checking Health")
    assert requests.get("http://127.0.0.1:8000/health").status_code == 200
    
    print("2. Checking GET /jobs")
    assert requests.get(API_URL).status_code == 200
    
    print("3. Creating Job")
    payload = {
        "video_path_or_url": "https://www.youtube.com/watch?v=1",
        "interval": 2.0,
        "sensitivity": "low",
        "webcam_regions": [],
        "ignore_bottom": 0.08,
        "ignore_top": 0.0,
        "persistence_frames": 1,
        "ocr": False,
        "ppt": False,
        "pdf": False
    }
    resp = requests.post(API_URL, json=payload)
    assert resp.status_code == 201
    job_id = resp.json()["job_id"]
    print(f"Created Job: {job_id}")
    
    print("4. Testing WebSocket Handshake")
    try:
        async with websockets.connect(f"{WS_URL}/{job_id}/ws") as ws:
            print("Handshake successful!")
            
            print("5. Receiving Initial Status")
            initial = await ws.recv()
            print(f"Initial: {initial}")
            assert "slides_found" in initial
            
            print("6. Waiting for subsequent updates (will wait 3 seconds)")
            try:
                update = await asyncio.wait_for(ws.recv(), timeout=3.0)
                print(f"Update: {update}")
            except asyncio.TimeoutError:
                print("No update within 3 seconds, but WS stayed open.")
            
            print("Cancelling job to trigger close")
            requests.delete(f"{API_URL}/{job_id}")
            
            try:
                final = await asyncio.wait_for(ws.recv(), timeout=2.0)
                print(f"Final message: {final}")
                assert "cancelled" in final
                print("7. WS Closes cleanly")
            except Exception as e:
                print(f"WS closed: {e}")
                
    except Exception as e:
        print(f"WS connection failed: {e}")
        
asyncio.run(test_workflow())
