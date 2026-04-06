#!/usr/bin/env python3
"""
ffuf_helper.py — вспомогательный скрипт для работы с ffuf.

Функции:
  analyze    — анализ JSON-результатов ffuf, поиск аномалий
  create-req — создание шаблона req.txt для аутентифицированного фаззинга
  wordlist   — генерация словарей (числовые диапазоны)
"""

import argparse
import json
import sys
from pathlib import Path


def cmd_analyze(args):
    """Анализ JSON-результатов ffuf на аномалии."""
    path = Path(args.file)
    if not path.exists():
        print(f"Error: file not found: {path}")
        sys.exit(1)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    results = data.get("results", [])
    if not results:
        print("No results found in the file.")
        return

    print(f"Total results: {len(results)}\n")

    # Group by status code
    by_status = {}
    for r in results:
        status = r.get("status", 0)
        by_status.setdefault(status, []).append(r)

    print("=== Status Code Distribution ===")
    for status in sorted(by_status):
        count = len(by_status[status])
        print(f"  {status}: {count} responses")

    # Group by response size to find anomalies
    sizes = [r.get("length", 0) for r in results]
    if sizes:
        from collections import Counter

        size_counts = Counter(sizes)
        most_common_size, most_common_count = size_counts.most_common(1)[0]

        print(f"\n=== Response Size Analysis ===")
        print(f"  Most common size: {most_common_size} bytes ({most_common_count} responses)")

        anomalies = [r for r in results if r.get("length", 0) != most_common_size]
        if anomalies:
            print(f"  Anomalies (different size): {len(anomalies)}")
            print(f"\n=== Interesting Findings ===")
            for r in anomalies[:20]:
                url = r.get("url", r.get("input", {}).get("FUZZ", "?"))
                status = r.get("status", "?")
                length = r.get("length", "?")
                words = r.get("words", "?")
                print(f"  [{status}] {url} — {length} bytes, {words} words")
            if len(anomalies) > 20:
                print(f"  ... and {len(anomalies) - 20} more")
        else:
            print("  No anomalies detected — all responses have the same size.")

    # Check for interesting keywords in URLs
    interesting = ["admin", "api", "backup", "config", ".git", "debug",
                   "test", "dev", "staging", "internal", "secret", "token",
                   "upload", "dashboard", ".env", "swagger", "graphql"]

    found = []
    for r in results:
        input_val = r.get("input", {}).get("FUZZ", "")
        url = r.get("url", "")
        combined = f"{input_val} {url}".lower()
        for kw in interesting:
            if kw in combined:
                found.append((kw, r))
                break

    if found:
        print(f"\n=== Potentially Interesting Endpoints ===")
        for kw, r in found[:15]:
            url = r.get("url", r.get("input", {}).get("FUZZ", "?"))
            status = r.get("status", "?")
            length = r.get("length", "?")
            print(f"  [{status}] {url} — {length} bytes (keyword: {kw})")


def cmd_create_req(args):
    """Создание шаблона req.txt."""
    method = args.method.upper()
    url = args.url

    # Parse URL into host and path
    from urllib.parse import urlparse

    parsed = urlparse(url)
    host = parsed.netloc or parsed.hostname or "target.com"
    path = parsed.path or "/"
    if parsed.query:
        path += f"?{parsed.query}"

    lines = [
        f"{method} {path} HTTP/1.1",
        f"Host: {host}",
        "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    ]

    if args.headers:
        for h in args.headers:
            lines.append(h)

    lines.append("Accept: application/json")
    lines.append("Connection: close")

    if args.data:
        content_type_set = any("content-type" in h.lower() for h in (args.headers or []))
        if not content_type_set:
            if args.data.strip().startswith("{"):
                lines.insert(-1, "Content-Type: application/json")
            else:
                lines.insert(-1, "Content-Type: application/x-www-form-urlencoded")
        lines.append("")
        lines.append(args.data)
    else:
        lines.append("")

    content = "\r\n".join(lines)

    output = Path(args.output)
    output.write_text(content, encoding="utf-8")
    print(f"Request template saved to: {output}")
    print(f"\nUsage:")
    print(f"  ffuf --request {output} -w wordlist.txt -ac")
    print(f"\nContent:")
    print(content)


def cmd_wordlist(args):
    """Генерация словарей."""
    output = Path(args.output)

    if args.type == "numbers":
        start = args.start
        end = args.end
        step = args.step or 1
        entries = [str(i) for i in range(start, end + 1, step)]
    elif args.type == "padded":
        start = args.start
        end = args.end
        step = args.step or 1
        width = len(str(end))
        entries = [str(i).zfill(width) for i in range(start, end + 1, step)]
    elif args.type == "hex":
        start = args.start
        end = args.end
        step = args.step or 1
        entries = [hex(i)[2:] for i in range(start, end + 1, step)]
    else:
        print(f"Unknown type: {args.type}")
        sys.exit(1)

    output.write_text("\n".join(entries) + "\n", encoding="utf-8")
    print(f"Wordlist saved to: {output}")
    print(f"  Type: {args.type}")
    print(f"  Range: {args.start}-{args.end} (step {args.step or 1})")
    print(f"  Total entries: {len(entries)}")


def main():
    parser = argparse.ArgumentParser(
        description="ffuf helper — analyze results, create requests, generate wordlists"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # analyze
    p_analyze = subparsers.add_parser("analyze", help="Analyze ffuf JSON results")
    p_analyze.add_argument("file", help="Path to ffuf JSON results file")

    # create-req
    p_req = subparsers.add_parser("create-req", help="Create req.txt template")
    p_req.add_argument("-o", "--output", default="req.txt", help="Output file (default: req.txt)")
    p_req.add_argument("-m", "--method", default="GET", help="HTTP method (default: GET)")
    p_req.add_argument("-u", "--url", required=True, help="Target URL")
    p_req.add_argument("-H", "--headers", action="append", help="Headers (repeatable)")
    p_req.add_argument("-d", "--data", help="Request body")

    # wordlist
    p_wl = subparsers.add_parser("wordlist", help="Generate wordlists")
    p_wl.add_argument("-o", "--output", default="wordlist.txt", help="Output file")
    p_wl.add_argument("-t", "--type", choices=["numbers", "padded", "hex"], default="numbers",
                       help="Wordlist type (default: numbers)")
    p_wl.add_argument("-s", "--start", type=int, default=1, help="Start value (default: 1)")
    p_wl.add_argument("-e", "--end", type=int, default=1000, help="End value (default: 1000)")
    p_wl.add_argument("--step", type=int, default=1, help="Step (default: 1)")

    args = parser.parse_args()

    if args.command == "analyze":
        cmd_analyze(args)
    elif args.command == "create-req":
        cmd_create_req(args)
    elif args.command == "wordlist":
        cmd_wordlist(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
