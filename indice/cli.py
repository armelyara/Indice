"""
cli.py -- command-line entry point for Indice.

    indice serve   [--host H] [--port P] [--reload] [--open]
    indice analyze <path> [--subject "a, b"] [--format md|pdf] [--out FILE]
    indice app     (local desktop window, no browser)
"""
from __future__ import annotations

import argparse
import os
import sys


def _cmd_serve(args):
    import uvicorn
    if args.host not in ("127.0.0.1", "localhost", ""):
        # Exposed beyond this machine: never run on a missing or shipped default passphrase.
        passphrase = os.environ.get("INDICE_PASSPHRASE", "")
        if not passphrase or passphrase == "indice":
            print("ERROR: host %s exposes Indice beyond this machine. Set a strong "
                  "INDICE_PASSPHRASE (not the default) before serving on the network." % args.host,
                  file=sys.stderr)
            sys.exit(2)
        print("WARNING: host %s exposes Indice beyond this machine. Put it behind a "
              "reverse proxy / TLS." % args.host, file=sys.stderr)
    if args.open:
        import threading
        import webbrowser
        host = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
        url = "http://%s:%d" % (host, args.port)
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("indice.server:app", host=args.host, port=args.port, reload=args.reload)


def _free_port():
    """Pick a free TCP port on the loopback interface."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until_up(port, timeout=30.0):
    """Block until the local server accepts connections, or the timeout elapses."""
    import socket
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.1)
    return False


def _cmd_app(args):
    """Run Indice as a local desktop window: all processing stays on this machine."""
    import threading
    # Keep every file this run produces in a stable, user-visible folder.
    if not os.environ.get("INDICE_DATA"):
        data_dir = os.path.join(os.path.expanduser("~"), "Documents", "Indice")
        os.makedirs(data_dir, exist_ok=True)
        os.environ["INDICE_DATA"] = data_dir
    # Let the server enable desktop-only features (Réglages > Application, open folder).
    os.environ["INDICE_DESKTOP"] = "1"

    try:
        import webview
    except ImportError:
        print("La fenêtre desktop requiert pywebview. Installez-le : pip install \"indice[desktop]\"",
              file=sys.stderr)
        return 2

    import uvicorn
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    # Import the app only after INDICE_DATA is set, so it reads the right data folder.
    from .server import app
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    if not _wait_until_up(port):
        server.should_exit = True
        print("Le serveur local n'a pas démarré à temps.", file=sys.stderr)
        return 1

    url = "http://127.0.0.1:%d" % port
    webview.create_window("Indice", url, width=1280, height=820, min_size=(1024, 700))
    webview.start()  # blocks until the window is closed
    server.should_exit = True
    return 0


def _collect_files(path):
    if os.path.isfile(path):
        return [path]
    out = []
    if os.path.isdir(path):
        for root, _dirs, names in os.walk(path):
            for n in sorted(names):
                out.append(os.path.join(root, n))
    return out


def _cmd_analyze(args):
    from . import doc_ingest, dossier_analyze, dossier_export
    files = _collect_files(args.path)
    if not files:
        print("Aucun fichier a analyser dans : %s" % args.path, file=sys.stderr)
        return 2
    sources = []
    for i, f in enumerate(files):
        if not doc_ingest.is_text_like(f):
            continue
        try:
            text = doc_ingest.extract_text(f)
        except Exception as exc:
            print("  (ignore) %s : %s" % (os.path.basename(f), exc), file=sys.stderr)
            continue
        sources.append({
            "id": "s%d" % (i + 1), "title": os.path.basename(f), "url": "",
            "published_date": "", "platform": "fichier local",
            "orientation": "source", "raw_text": text,
        })
    if not sources:
        print("Aucun texte exploitable (formats : txt, md, csv, pdf, docx, images).",
              file=sys.stderr)
        return 2
    dossier = {"id": "CLI", "name": os.path.basename(os.path.abspath(args.path)) or "dossier",
               "operator": "cli", "sources": sources}
    analysis = dossier_analyze.analyze(dossier, args.subject or "")
    if args.format == "pdf":
        data = dossier_export.to_pdf(dossier, analysis)
        out = args.out or (dossier["name"] + ".pdf")
        with open(out, "wb") as fh:
            fh.write(data)
        print("Rapport PDF ecrit : %s" % out)
    else:
        md = dossier_export.to_markdown(dossier, analysis)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(md)
            print("Rapport Markdown ecrit : %s" % args.out)
        else:
            print(md)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="indice", description="Indice - du cas au dossier.")
    sub = p.add_subparsers(dest="cmd")

    ps = sub.add_parser("serve", help="Lancer l'interface web locale.")
    ps.add_argument("--host", default="127.0.0.1")
    ps.add_argument("--port", type=int, default=8000)
    ps.add_argument("--reload", action="store_true")
    ps.add_argument("--open", action="store_true", help="Ouvrir le navigateur au demarrage.")
    ps.set_defaults(func=_cmd_serve)

    pp = sub.add_parser("app", help="Lancer Indice dans une fenetre desktop locale.")
    pp.set_defaults(func=_cmd_app)

    pa = sub.add_parser("analyze", help="Analyser un fichier/dossier -> rapport.")
    pa.add_argument("path")
    pa.add_argument("--subject", default="", help="Sujet / selecteurs (separes par des virgules).")
    pa.add_argument("--format", choices=["md", "pdf"], default="md")
    pa.add_argument("--out", help="Fichier de sortie (sinon stdout pour md).")
    pa.set_defaults(func=_cmd_analyze)

    args = p.parse_args(argv)
    if not getattr(args, "cmd", None):
        p.print_help()
        return 1
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
