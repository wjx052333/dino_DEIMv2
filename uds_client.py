#!/usr/bin/env python3
"""
Standalone UDS client — for testing the nanobot UDS channel
or sending detection events from detect_video.py.

Usage:
    # Interactive mode (type messages, Ctrl-D to quit):
    python uds_client.py

    # Send a single message and exit:
    python uds_client.py "帮我查询 person 轨迹"

    # Send a detection event:
    python uds_client.py --event person 0.95 track42 atrium_video

    # Connect to a custom socket:
    python uds_client.py --socket /tmp/mybot.sock "hello"
"""

import argparse
import asyncio
import json
import sys


DEFAULT_SOCKET = "/tmp/nanobot_uds.sock"


def build_event_message(class_name: str, confidence: float, track_id: str, video_name: str) -> dict:
    return {
        "sender_id": "detector",
        "chat_id": "alerts",
        "content": (
            f"🚨 检测到目标：{class_name}，"
            f"置信度 {confidence:.2f}，"
            f"轨迹 {track_id}，"
            f"视频 {video_name}"
        ),
        "metadata": {
            "class_name": class_name,
            "confidence": confidence,
            "track_id": track_id,
            "video_name": video_name,
            "event_type": "detection_alert",
        },
    }


async def send_and_receive(socket_path: str, messages: list[dict], reply_timeout: float = 20.0) -> None:
    """Connect, send messages one by one, print replies, then disconnect."""
    try:
        reader, writer = await asyncio.open_unix_connection(socket_path)
    except FileNotFoundError:
        print(f"[ERROR] Socket not found: {socket_path}", file=sys.stderr)
        print("        Is nanobot gateway running with UDS channel enabled?", file=sys.stderr)
        sys.exit(1)
    except ConnectionRefusedError:
        print(f"[ERROR] Connection refused: {socket_path}", file=sys.stderr)
        sys.exit(1)

    print(f"[connected] {socket_path}")

    async def read_replies():
        async for raw in reader:
            line = raw.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                print(f"\n[reply] {data.get('content', data)}\n>>> ", end="", flush=True)
            except json.JSONDecodeError:
                print(f"\n[raw reply] {line.decode()}\n>>> ", end="", flush=True)

    reply_task = asyncio.create_task(read_replies())

    for msg in messages:
        line = json.dumps(msg, ensure_ascii=False) + "\n"
        writer.write(line.encode())
        await writer.drain()
        print(f"[sent] {msg['content'][:80]}")

    # Wait for replies (LLM may take several seconds)
    await asyncio.sleep(reply_timeout)
    reply_task.cancel()
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:
        pass


async def interactive(socket_path: str) -> None:
    """Interactive chat mode: read from stdin, send to socket, print replies."""
    try:
        reader, writer = await asyncio.open_unix_connection(socket_path)
    except FileNotFoundError:
        print(f"[ERROR] Socket not found: {socket_path}", file=sys.stderr)
        sys.exit(1)

    print(f"[connected] {socket_path}")
    print("Type messages and press Enter. Ctrl-D or 'quit' to exit.\n")

    loop = asyncio.get_event_loop()

    async def read_replies():
        async for raw in reader:
            line = raw.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                print(f"\n[nanobot] {data.get('content', data)}\n>>> ", end="", flush=True)
            except json.JSONDecodeError:
                print(f"\n[raw] {line.decode()}\n>>> ", end="", flush=True)

    reply_task = asyncio.create_task(read_replies())

    chat_id = "interactive"
    try:
        while True:
            print(">>> ", end="", flush=True)
            try:
                text = await loop.run_in_executor(None, sys.stdin.readline)
            except EOFError:
                break

            text = text.strip()
            if not text:
                continue
            if text.lower() in ("quit", "exit"):
                break

            msg = {
                "sender_id": "user",
                "chat_id": chat_id,
                "content": text,
            }
            writer.write((json.dumps(msg, ensure_ascii=False) + "\n").encode())
            await writer.drain()
    finally:
        reply_task.cancel()
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        print("\n[disconnected]")


def main() -> None:
    parser = argparse.ArgumentParser(description="UDS client for nanobot")
    parser.add_argument("message", nargs="?", help="Single message to send (omit for interactive mode)")
    parser.add_argument("--socket", default=DEFAULT_SOCKET, help=f"Socket path (default: {DEFAULT_SOCKET})")
    parser.add_argument("--chat-id", default="default", help="Chat/session ID (default: default)")
    parser.add_argument("--sender-id", default="user", help="Sender ID (default: user)")
    parser.add_argument(
        "--event",
        nargs=4,
        metavar=("CLASS", "CONFIDENCE", "TRACK_ID", "VIDEO"),
        help="Send detection event: CLASS CONFIDENCE TRACK_ID VIDEO",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=20.0,
        help="Seconds to wait for reply in non-interactive mode (default: 20)",
    )
    args = parser.parse_args()

    if args.event:
        class_name, confidence, track_id, video_name = args.event
        msg = build_event_message(class_name, float(confidence), track_id, video_name)
        asyncio.run(send_and_receive(args.socket, [msg], args.timeout))

    elif args.message:
        msg = {
            "sender_id": args.sender_id,
            "chat_id": args.chat_id,
            "content": args.message,
        }
        asyncio.run(send_and_receive(args.socket, [msg], args.timeout))

    else:
        asyncio.run(interactive(args.socket))


if __name__ == "__main__":
    main()
