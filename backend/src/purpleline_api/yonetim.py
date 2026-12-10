"""Purpleline yönetim komutları (sunucuda, Coolify > purpleline-api > Terminal'den çalıştırılır).

    python -m purpleline_api.yonetim sifre-sifirla --eposta ad@ornek.com

Yeni şifre ekranda görünmeden iki kez sorulur (en az 8 karakter). Hesap kilidi kaldırılır ve kişinin
açık oturumları kapatılır; kişi yeni şifreyle yeniden giriş yapar.
"""

import argparse
import getpass
import os
import sys

from sqlalchemy import delete, func, select

from purpleline_api.auth import _hasher
from purpleline_api.db import SessionLocal
from purpleline_api.models import User, UserSession

MIN_UZUNLUK, MAX_UZUNLUK = 8, 128


def sifre_sor() -> str:
    if sifre := os.getenv("PURPLELINE_YENI_SIFRE"):  # otomatik testler için
        return sifre
    while True:
        s1 = getpass.getpass(f"Yeni şifre (en az {MIN_UZUNLUK} karakter): ")
        if not MIN_UZUNLUK <= len(s1) <= MAX_UZUNLUK:
            print(f"Şifre {MIN_UZUNLUK}-{MAX_UZUNLUK} karakter olmalı.")
            continue
        if s1 != getpass.getpass("Yeni şifre (tekrar): "):
            print("Şifreler aynı değil.")
            continue
        return s1


def sifre_sifirla(eposta: str) -> int:
    eposta = eposta.strip().lower()
    with SessionLocal() as session:
        kullanici = session.scalar(select(User).where(func.lower(User.email) == eposta))
        if kullanici is None:
            print(f"{eposta} adında bir Purpleline kullanıcısı yok.")
            return 1
        kullanici.password_hash = _hasher.hash(sifre_sor())
        kullanici.failed_logins = 0
        kullanici.locked_until = None
        kapatilan = session.execute(delete(UserSession).where(UserSession.user_id == kullanici.id)).rowcount
        session.commit()
    print(f"Şifre değiştirildi: {eposta} (hesap kilidi kaldırıldı, {kapatilan} açık oturum kapatıldı).")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="python -m purpleline_api.yonetim", description="Purpleline yönetim komutları")
    alt = p.add_subparsers(dest="komut", required=True)
    s = alt.add_parser("sifre-sifirla", help="Bir kullanıcının şifresini değiştirir")
    s.add_argument("--eposta", required=True)
    a = p.parse_args()
    if a.komut == "sifre-sifirla":
        return sifre_sifirla(a.eposta)
    return 2


if __name__ == "__main__":
    sys.exit(main())
