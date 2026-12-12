"""Single-process desktop server. Isolate browser seeks from Windows proactor resets."""
import argparse
import asyncio
import sys
import uvicorn


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--port", type=int, default=8765)
    options = args.parse_args()
    config = uvicorn.Config("backend.main:app", host="127.0.0.1", port=options.port, access_log=False)
    server = uvicorn.Server(config)
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop
    try:
        asyncio.run(server.serve(), loop_factory=factory)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
