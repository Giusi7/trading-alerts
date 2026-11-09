"""Carteiro: envia e-mails pelo Gmail usando uma senha de app.

Variáveis de ambiente (configuradas como Secrets no GitHub):
  GMAIL_ADDRESS       -> conta que envia e recebe (ex.: alertas@gmail.com)
  GMAIL_APP_PASSWORD  -> senha de app de 16 letras gerada no Google
  ALERT_TO            -> (opcional) destinatário; padrão = GMAIL_ADDRESS
"""

from __future__ import annotations

import argparse
import os
import smtplib
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

DISCLAIMER = "Ferramenta de apoio à decisão — não é garantia de resultado."


def send_email(subject: str, body: str) -> None:
    sender = os.environ.get("GMAIL_ADDRESS", "").strip()
    password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    to = os.environ.get("ALERT_TO", "").strip() or sender

    if not sender or not password:
        raise SystemExit(
            "Faltam os segredos GMAIL_ADDRESS e/ou GMAIL_APP_PASSWORD."
        )

    if DISCLAIMER not in body:
        body = f"{body.rstrip()}\n\n{DISCLAIMER}\n"

    msg = EmailMessage()
    # Nome de remetente simples e pessoal, texto puro: parece um e-mail
    # normal e evita filtros de promoção/spam.
    msg["From"] = f"Trading Alertas <{sender}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg["X-Priority"] = "1"
    msg["Importance"] = "High"
    msg.set_content(body)

    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.login(sender, password)
        smtp.send_message(msg)

    print(f"E-mail enviado: {subject!r}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Envia um e-mail de alerta.")
    p.add_argument("--subject", required=True)
    p.add_argument("--body", help="Texto do e-mail (ou use --body-file)")
    p.add_argument("--body-file", help="Arquivo com o texto do e-mail")
    a = p.parse_args(argv)

    if a.body_file:
        with open(a.body_file, encoding="utf-8") as f:
            body = f.read()
    elif a.body:
        body = a.body
    else:
        body = sys.stdin.read()

    send_email(a.subject, body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
