"""Launch the Adaptive Web Agent Studio: python -m web_chat [--port 8080] [--open]."""

import argparse
import threading
import time
import webbrowser

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Run the Adaptive Web Agent Studio web interface.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--open", action="store_true", help="Automatically open the studio in default browser")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    print(f"\n  Adaptive Web Agent Studio (KH1-N5) -> {url}\n  Press Ctrl+C to stop.\n", flush=True)
    if args.open:
        threading.Thread(target=lambda: (time.sleep(0.8), webbrowser.open(url)), daemon=True).start()
    uvicorn.run("web_chat.app:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
