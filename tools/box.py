"""Запечатывает готовый шаблон договора открытым ключом хостинга.

Репозиторий выкладки открытый, поэтому новый шаблон кладём в api/tpl-new/ только
запечатанным: открыть его может один хостинг (закрытый ключ лежит в api/data/docs/).
Будильник хостинга (api/tick.php) сам ставит такой шаблон во все кабинеты,
прежний остаётся копией, вернуть его можно кнопкой в кабинете Юрия.

  python3 box.py <открытый-ключ.pem> <шаблон.docx> <api/tpl-new/ip.docx.box>
Открытый ключ: https://agregatory.pro/api/docs.php?a=tplpub (поле pub).
Формат: 'AGB1' | длина 2 байта | ключ AES под RSA-OAEP | nonce 12 байт | шифртекст с тегом.
"""
import os
import struct
import sys
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def main():
    pub_file, src, dst = sys.argv[1:4]
    pub = serialization.load_pem_public_key(open(pub_file, 'rb').read())
    data = open(src, 'rb').read()
    if data[:2] != b'PK' or b'word/document.xml' not in data:
        raise SystemExit('это не файл Word (.docx)')
    k, nonce = os.urandom(32), os.urandom(12)
    # OAEP с SHA-1: так его понимает PHP (OPENSSL_PKCS1_OAEP_PADDING)
    ek = pub.encrypt(k, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1(), label=None))
    ct = AESGCM(k).encrypt(nonce, data, b'agregatory-tpl-box')
    os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
    open(dst, 'wb').write(b'AGB1' + struct.pack('>H', len(ek)) + ek + nonce + ct)
    print(dst, os.path.getsize(dst))


if __name__ == '__main__':
    main()
