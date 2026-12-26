import asyncio
import websockets
async def test():
    try:
        async with websockets.connect("ws://127.0.0.1:8000/jobs/ws/class/123", extra_headers={"Origin": "http://localhost:8080"}) as ws:
            print("Connected!")
    except Exception as e:
        print("Failed:", e)
asyncio.run(test())
