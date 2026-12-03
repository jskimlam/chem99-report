# -*- coding: utf-8 -*-
# 설치: pip install cryptography
# chem99-report 주차별 아카이브 관리 스크립트 (비밀번호 암호화 게시)
# 사용법 (레포 루트에서 실행, 파이썬 3.8 이상)
#   python3 scripts/archive.py add <파일이 있는 폴더>   # 새 주 파일을 암호화해 archive/YYYY-Wnn/ 에 저장하고 허브 갱신
#   python3 scripts/archive.py lock                     # archive/ 에 남아 있는 평문 파일을 모두 암호화
#   python3 scripts/archive.py passwd                   # 비밀번호 변경(전체 파일 다시 암호화)
#   python3 scripts/archive.py build                    # 허브(index.html)와 archive/index.json 재생성
# 비밀번호는 실행 중 입력하거나 환경변수 CHEM99_PW(변경 시 새 비밀번호는 CHEM99_NEW_PW)로 넘깁니다.
# 비밀번호는 저장소 어디에도 저장하지 않습니다. scripts/lock.json 에는 salt와 확인용 암호문만 들어갑니다.
#
# 인식하는 파일 이름 (기준 금요일 YYYYMMDD가 이름에 들어 있어야 함)
#   chem99레포트_SM_20261120.html               → 회사양식 HTML 보고서 (잠금 화면이 붙은 HTML로 저장)
#   chem99레포트_SM_20261120_전체_S01-S21.pptx  → PPT 전체 저장본 (…pptx.enc 로 저장)
#   chem99_SM_번역_20261120.md                  → 번역본 (…md.enc 로 저장)
# 주차 폴더 이름은 기준 금요일의 ISO 주차입니다 (예: 2026-11-20 → 2026-W47). 원문 회차(제NN기)와 다릅니다.

import base64                                           # 바이너리를 글자로 바꾸기
import datetime                                         # ISO 주차 계산
import getpass                                          # 비밀번호 입력(화면에 안 보임)
import hashlib                                          # PBKDF2 열쇠 만들기
import html                                             # HTML 특수문자 처리
import json                                             # 설정·목록 파일
import os                                               # 환경변수·난수
import re                                               # 파일 이름 규칙
import sys                                              # 명령행 인자
import unicodedata                                      # 한글 비밀번호 정규화
from pathlib import Path                                # 경로 처리
from urllib.parse import quote                          # 한글 파일 이름 인코딩

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM    # AES-256-GCM 암호화
except ImportError:                                                    # 라이브러리가 없으면 한글로 안내
    print('오류: 암호화 라이브러리가 없습니다. "pip install cryptography" 를 먼저 실행하세요.')
    sys.exit(1)

ROOT = Path(__file__).resolve().parent.parent           # 레포 루트
ARCHIVE = ROOT / 'archive'                              # 주차별 보관 폴더
CONF = ROOT / 'scripts' / 'lock.json'                   # 잠금 설정(salt·반복 횟수·확인용 암호문)
ITER = 600000                                           # PBKDF2 반복 횟수
CHECK_TEXT = b'chem99-ok'                               # 비밀번호 확인용 평문
MARK = '<!-- chem99-locked -->'                         # 잠금 처리된 HTML 표시
PRODUCTS = ['SM', 'AN', 'BD', 'BPA', 'MMA']             # 허브에 표시할 품목 순서
PRODUCT_NAME = {                                        # 품목 한글 이름
    'SM': '스티렌모노머 (SM)', 'AN': '아크릴로니트릴 (AN)', 'BD': '부타디엔 (BD)',
    'BPA': '비스페놀A (BPA)', 'MMA': '메틸메타크릴레이트 (MMA)'
}
RE_HTML = re.compile(r'^chem99레포트_([A-Za-z0-9]+)_(\d{8})\.html$')                      # HTML 이름 규칙
RE_PPTX = re.compile(r'^chem99레포트_([A-Za-z0-9]+)_(\d{8})_전체_S\d+-S\d+\.pptx(?:\.enc)?$')  # PPT 이름 규칙
RE_MD = re.compile(r'^chem99_([A-Za-z0-9]+)_번역_(\d{8})\.md(?:\.enc)?$')                 # 번역본 이름 규칙


def fail(msg):
    """한글 오류 메시지를 출력하고 종료합니다."""
    print('오류: ' + msg)                               # 안내 출력
    sys.exit(1)                                         # 비정상 종료


def b64(data):
    """바이트 → base64 문자열."""
    return base64.b64encode(data).decode('ascii')       # 글자로 변환


# ---------------------------------------------------------------- 암호화 ----
def derive(pw, salt, iterations=ITER):
    """비밀번호 + salt → 32바이트 열쇠(브라우저의 WebCrypto 계산과 같음)."""
    norm = unicodedata.normalize('NFC', pw.strip()).encode('utf-8')        # 앞뒤 공백 제거·정규화
    return hashlib.pbkdf2_hmac('sha256', norm, salt, iterations, 32)       # 열쇠 생성


def seal(key, data):
    """평문 → IV(12바이트) + 암호문."""
    iv = os.urandom(12)                                 # 파일마다 새 IV
    return iv + AESGCM(key).encrypt(iv, data, None)     # 암호화


def unseal(key, blob):
    """IV + 암호문 → 평문. 열쇠가 틀리면 예외."""
    return AESGCM(key).decrypt(blob[:12], blob[12:], None)                 # 복호화


def ask_password(env, prompt):
    """환경변수에 있으면 그대로, 없으면 화면에 보이지 않게 입력받습니다."""
    pw = os.environ.get(env) or getpass.getpass(prompt)                    # 입력
    if len(pw.strip()) < 4:                                                # 너무 짧으면 거부
        fail('비밀번호는 4자 이상이어야 합니다.')
    return pw


def load_conf():
    """잠금 설정을 읽습니다. 없으면 None."""
    if not CONF.is_file():                              # 설정 파일 없음
        return None
    return json.loads(CONF.read_text(encoding='utf-8'))                    # JSON 읽기


def new_conf(pw):
    """새 salt로 잠금 설정을 만들고 저장합니다. 반환: (설정, 열쇠)."""
    salt = os.urandom(16)                               # 새 salt
    key = derive(pw, salt)                              # 열쇠
    conf = {'salt': b64(salt), 'iter': ITER, 'check': b64(seal(key, CHECK_TEXT))}   # 설정 내용
    CONF.write_text(json.dumps(conf, indent=2), encoding='utf-8')          # 저장
    return conf, key


def open_conf(env='CHEM99_PW'):
    """비밀번호를 받아 기존 설정과 맞는지 확인합니다. 설정이 없으면 새로 만듭니다."""
    pw = ask_password(env, '보고서 비밀번호: ')          # 비밀번호 입력
    conf = load_conf()                                  # 기존 설정
    if conf is None:                                    # 처음 실행
        return new_conf(pw)
    key = derive(pw, base64.b64decode(conf['salt']), conf['iter'])         # 열쇠 계산
    try:
        unseal(key, base64.b64decode(conf['check']))    # 확인용 암호문 풀기
    except Exception:                                   # 틀리면 중단(파일마다 비밀번호가 달라지는 사고 방지)
        fail('비밀번호가 기존 설정과 다릅니다. 바꾸려면 "passwd" 명령을 쓰세요.')
    return conf, key


# ---------------------------------------------------------- 브라우저 쪽 ----
CRYPTO_JS = r'''
  var STORE = 'chem99-key';                                              // 이 탭에서만 기억(탭을 닫으면 지워짐)
  function fromB64(s) { var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function toB64(u) { var s = ''; for (var i = 0; i < u.length; i++) s += String.fromCharCode(u[i]); return btoa(s); }
  async function keyFrom(pw) {                                           // 비밀번호 → 열쇠
    var base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw.trim().normalize('NFC')), 'PBKDF2', false, ['deriveBits']);
    var bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', salt: fromB64(CONF.salt), iterations: CONF.iter, hash: 'SHA-256' }, base, 256);
    return new Uint8Array(bits);
  }
  async function unseal(raw, blob) {                                     // IV(12) + 암호문 → 평문
    var key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
    return new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: blob.slice(0, 12) }, key, blob.slice(12)));
  }
  function savedKey() { try { var s = sessionStorage.getItem(STORE); return s ? fromB64(s) : null; } catch (e) { return null; } }
  function saveKey(raw) { try { sessionStorage.setItem(STORE, toB64(raw)); } catch (e) { } }
  function clearKey() { try { sessionStorage.removeItem(STORE); } catch (e) { } }
  function say(t) { document.getElementById('msg').textContent = t; }
'''

LOCK_CSS = '''
  .lockbox{max-width:340px;margin:12vh auto 0;background:#fff;border:1px solid #d9d9d9;border-radius:12px;padding:26px 22px;text-align:center}
  .lockbox h2{margin:0 0 6px;font-size:19px;color:#0c4270}
  .lockbox p{margin:0 0 14px;font-size:13px;color:#595959;line-height:1.6;word-break:keep-all}
  .lockbox input{box-sizing:border-box;width:100%;padding:11px 12px;font-size:16px;border:1px solid #bfbfbf;border-radius:8px;margin-bottom:8px}
  .lockbox button{width:100%;padding:11px;font-size:15px;font-weight:700;color:#fff;background:#0c4270;border:0;border-radius:8px;cursor:pointer}
  #msg{min-height:18px;margin-top:10px;font-size:13px;color:#d00000}
'''

LOCK_FORM = '''<form class="lockbox" id="lockform">
  <h2>비밀번호 확인</h2>
  <p>__WHAT__</p>
  <input type="password" id="pw" autocomplete="current-password" placeholder="비밀번호" aria-label="비밀번호">
  <button type="submit">열기</button>
  <div id="msg"></div>
</form>'''


def conf_js(conf):
    """브라우저에 넘길 설정(비밀번호는 없음)."""
    return 'var CONF = ' + json.dumps({'salt': conf['salt'], 'iter': conf['iter'], 'check': conf['check']}) + ';'


def wrap_html(plain, title, conf, key):
    """보고서 HTML 전체를 암호화해 잠금 화면이 붙은 HTML로 만듭니다."""
    payload = b64(seal(key, plain))                     # 보고서 암호화
    js = '''(function () {
  ''' + conf_js(conf) + CRYPTO_JS + '''
  async function show(raw) {                                             // 복호화해서 원래 보고서를 그대로 화면에 띄움
    var plain = await unseal(raw, fromB64(document.getElementById('payload').textContent.trim()));
    var text = new TextDecoder().decode(plain);
    document.open(); document.write(text); document.close();
  }
  window.addEventListener('load', function () {
    var form = document.getElementById('lockform');
    if (!window.crypto || !crypto.subtle) { form.hidden = false; say('이 브라우저에서는 열 수 없습니다. 최신 크롬·엣지·사파리에서 https 주소로 여세요.'); return; }
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault(); say('확인 중…');
      try { var raw = await keyFrom(document.getElementById('pw').value); await unseal(raw, fromB64(CONF.check)); saveKey(raw); await show(raw); }
      catch (e) { say('비밀번호가 올바르지 않습니다.'); }
    });
    var raw = savedKey();                                                // 같은 탭에서 이미 입력했으면 바로 열기
    setTimeout(async function () {
      if (raw) { try { await show(raw); return; } catch (e) { clearKey(); } }
      form.hidden = false; document.getElementById('pw').focus();
    }, 0);
  });
})();'''
    form = LOCK_FORM.replace('__WHAT__', html.escape(title)).replace('id="lockform"', 'id="lockform" hidden')
    return ('<!DOCTYPE html>\n' + MARK + '\n<html lang="ko">\n<head>\n<meta charset="UTF-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n'
            '<title>' + html.escape(title) + '</title>\n<style>body{margin:0;padding:0 16px;background:#f5f7fa;'
            'font-family:"Malgun Gothic","Apple SD Gothic Neo",Arial,sans-serif}' + LOCK_CSS + '</style>\n</head>\n<body>\n'
            + form + '\n<script type="text/plain" id="payload">' + payload + '</script>\n<script>\n' + js
            + '\n</script>\n</body>\n</html>\n')


def unwrap_html(text, key):
    """잠금 HTML → 원래 보고서 바이트(비밀번호 변경용)."""
    m = re.search(r'<script type="text/plain" id="payload">([^<]*)</script>', text)    # 암호문 찾기
    if not m:
        fail('잠금 HTML에서 암호문을 찾을 수 없습니다.')
    return unseal(key, base64.b64decode(m.group(1)))    # 복호화


# ---------------------------------------------------------------- 파일 처리 ----
def classify(name):
    """파일 이름 → (품목, 기준일 8자리, 종류) 또는 None. 종류는 html / pptx / md."""
    for kind, rx in (('html', RE_HTML), ('pptx', RE_PPTX), ('md', RE_MD)):
        m = rx.match(name)                              # 규칙 대조
        if m:
            return m.group(1).upper(), m.group(2), kind
    return None


def iso_week_dir(yyyymmdd):
    """기준 금요일 YYYYMMDD → 'YYYY-Wnn' (ISO 주차)."""
    try:
        d = datetime.date(int(yyyymmdd[:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))
    except ValueError:
        fail('날짜 형식이 올바르지 않습니다: ' + yyyymmdd)
    y, w, _ = d.isocalendar()
    return '%d-W%02d' % (y, w), d


def lock_file(src, dest_dir, conf, key):
    """파일 하나를 암호화해 dest_dir에 저장합니다. 이미 암호화된 파일은 건너뜁니다."""
    prod, ymd, kind = classify(src.name)                # 품목·종류
    data = src.read_bytes()                             # 원본 읽기
    if src.name.endswith('.enc'):                       # 이미 암호화된 PPT·번역본
        return None
    if kind == 'html':                                  # HTML은 같은 이름의 잠금 HTML로
        if MARK.encode('utf-8') in data[:200]:          # 이미 잠금 처리됨
            return None
        week, _ = iso_week_dir(ymd)
        title = 'CHEM99 %s 주간 시황 보고서 (%s)' % (prod, week)
        out = dest_dir / src.name
        out.write_text(wrap_html(data, title, conf, key), encoding='utf-8')
    else:                                               # PPT·번역본은 .enc 로
        out = dest_dir / (src.name + '.enc')
        out.write_bytes(seal(key, data))
    return out


def add_week(src):
    """폴더 안의 보고서 파일을 암호화해 archive/YYYY-Wnn/ 에 저장합니다."""
    src = Path(src)
    if not src.is_dir():
        fail('폴더를 찾을 수 없습니다: ' + str(src))
    found = [f for f in sorted(src.iterdir()) if f.is_file() and classify(f.name) and not f.name.endswith('.enc')]
    if not found:
        fail('인식할 수 있는 보고서 파일이 없습니다. 파일 이름 규칙은 이 스크립트 맨 위 설명을 확인하세요.')
    conf, key = open_conf()                             # 비밀번호 확인
    for f in found:
        wk, _ = iso_week_dir(classify(f.name)[1])
        dest = ARCHIVE / wk
        dest.mkdir(parents=True, exist_ok=True)
        out = lock_file(f, dest, conf, key)             # 암호화 저장(같은 이름이면 덮어씀)
        if out:
            print('암호화: %s → archive/%s/%s' % (f.name, wk, out.name))
        else:
            print('건너뜀(이미 잠금 처리된 파일): ' + f.name)
    build_index()


def lock_all():
    """archive/ 안에 남아 있는 평문 파일을 모두 암호화하고 평문은 지웁니다."""
    conf, key = open_conf()                             # 비밀번호 확인
    count = 0
    for f in sorted(ARCHIVE.glob('*/*')):
        if not (f.is_file() and classify(f.name)):
            continue
        out = lock_file(f, f.parent, conf, key)         # 암호화
        if out:
            if out != f:                                # PPT·번역본은 평문 원본 삭제
                f.unlink()
            count += 1
    print('암호화한 평문 파일: %d개' % count)
    build_index()


def change_password():
    """기존 비밀번호로 모두 풀어 새 비밀번호로 다시 암호화합니다."""
    if load_conf() is None:
        fail('잠금 설정이 없습니다. 먼저 "add" 또는 "lock"을 실행하세요.')
    _, old_key = open_conf()                            # 기존 비밀번호
    new_pw = ask_password('CHEM99_NEW_PW', '새 비밀번호: ')
    plain = {}                                          # 먼저 전부 풀어 보고
    for f in sorted(ARCHIVE.glob('*/*')):
        if not (f.is_file() and classify(f.name)):
            continue
        if f.name.endswith('.enc'):
            plain[f] = unseal(old_key, f.read_bytes())
        elif f.suffix == '.html':
            plain[f] = unwrap_html(f.read_text(encoding='utf-8'), old_key)
    conf, key = new_conf(new_pw)                        # 모두 성공하면 새 설정 저장
    for f, data in plain.items():
        if f.name.endswith('.enc'):
            f.write_bytes(seal(key, data))
        else:
            prod, ymd, _ = classify(f.name)
            title = 'CHEM99 %s 주간 시황 보고서 (%s)' % (prod, iso_week_dir(ymd)[0])
            f.write_text(wrap_html(data, title, conf, key), encoding='utf-8')
    print('비밀번호 변경 완료: %d개 파일' % len(plain))
    build_index()


def scan():
    """archive/ 아래를 훑어 주차별 목록을 만듭니다(최신 주 먼저)."""
    out = []
    if not ARCHIVE.is_dir():
        return out
    for wd in sorted(ARCHIVE.iterdir(), reverse=True):
        if not (wd.is_dir() and re.match(r'^\d{4}-W\d{2}$', wd.name)):
            continue
        prods, friday = {}, None
        for f in sorted(wd.iterdir()):
            c = classify(f.name) if f.is_file() else None
            if not c:
                continue
            prod, ymd, kind = c
            friday = friday or ymd
            prods.setdefault(prod, {})[kind] = f.name
        if prods:
            out.append({'week': wd.name, 'friday': friday, 'products': prods})
    return out


# ---------------------------------------------------------------- 허브 ----
def link(week, name, label):
    """HTML 보고서는 바로 열기, 암호화 파일은 브라우저에서 풀어 내려받기."""
    url = 'archive/%s/%s' % (week, quote(name))         # 상대 경로
    if name.endswith('.enc'):                           # PPT·번역본
        return '<a href="#" class="dl" data-src="%s" data-name="%s">%s</a>' % (url, html.escape(name[:-4]), label)
    return '<a href="%s">%s</a>' % (url, label)


HUB_JS = r'''
  function openHub() { document.getElementById('lockform').hidden = true; document.getElementById('content').hidden = false; }
  async function download(a) {                                           // 암호화 파일을 받아 풀어서 저장
    var raw = savedKey(); if (!raw) { location.reload(); return; }
    var label = a.textContent; a.textContent = '받는 중…';
    try {
      var res = await fetch(a.getAttribute('data-src'), { cache: 'no-cache' });
      if (!res.ok) throw new Error('nofile');
      var plain = await unseal(raw, new Uint8Array(await res.arrayBuffer()));
      var name = a.getAttribute('data-name');
      var type = /\.pptx$/.test(name) ? 'application/vnd.openxmlformats-officedocument.presentationml.presentation' : 'text/markdown;charset=utf-8';
      var url = URL.createObjectURL(new Blob([plain], { type: type }));
      var t = document.createElement('a'); t.href = url; t.download = name; document.body.appendChild(t); t.click(); t.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
    } catch (e) { alert(e.message === 'nofile' ? '파일을 찾을 수 없습니다.' : '파일을 열 수 없습니다. 새로고침 후 비밀번호를 다시 입력하세요.'); }
    a.textContent = label;
  }
  window.addEventListener('load', async function () {
    var form = document.getElementById('lockform');
    if (!window.crypto || !crypto.subtle) { say('이 브라우저에서는 열 수 없습니다. 최신 크롬·엣지·사파리에서 https 주소로 여세요.'); return; }
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault(); say('확인 중…');
      try { var raw = await keyFrom(document.getElementById('pw').value); await unseal(raw, fromB64(CONF.check)); saveKey(raw); say(''); openHub(); }
      catch (e) { say('비밀번호가 올바르지 않습니다.'); }
    });
    document.querySelectorAll('a.dl').forEach(function (a) { a.addEventListener('click', function (ev) { ev.preventDefault(); download(a); }); });
    document.getElementById('relock').addEventListener('click', function () { clearKey(); location.reload(); });
    var raw = savedKey();
    if (raw) { try { await unseal(raw, fromB64(CONF.check)); openHub(); return; } catch (e) { clearKey(); } }
    document.getElementById('pw').focus();
  });
'''


def render_hub(weeks, conf):
    """허브 페이지 HTML 문자열. 외부 라이브러리·CDN 없이 단독으로 열립니다."""
    order = lambda p: PRODUCTS.index(p) if p in PRODUCTS else 99
    rows = []
    for w in weeks:
        fr = w['friday']
        fr_txt = '%s-%s-%s' % (fr[:4], fr[4:6], fr[6:8])
        trs = []
        for prod in sorted(w['products'], key=order):
            p = w['products'][prod]
            cells = [
                link(w['week'], p['html'], '보고서 열기') if 'html' in p else '<span class="na">-</span>',
                link(w['week'], p['pptx'], 'PPT 받기') if 'pptx' in p else '<span class="na">-</span>',
                link(w['week'], p['md'], '번역본 받기') if 'md' in p else '<span class="na">-</span>',
            ]
            trs.append('<tr><td class="pn">%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                html.escape(PRODUCT_NAME.get(prod, prod)), cells[0], cells[1], cells[2]))
        rows.append(
            '<details class="wk"%s><summary><b>%s</b> <span class="fr">기준 금요일 %s · %d개 품목</span></summary>'
            '<table><thead><tr><th>품목</th><th>HTML</th><th>PPT</th><th>번역(MD)</th></tr></thead><tbody>%s</tbody></table></details>'
            % (' open' if not rows else '', html.escape(w['week']), fr_txt, len(w['products']), ''.join(trs)))
    body = ''.join(rows) if rows else '<p>아직 보관된 주차가 없습니다.</p>'
    form = LOCK_FORM.replace('__WHAT__', '사내 공유용 보고서입니다. 비밀번호를 입력하세요.')
    js = '(function () {\n  ' + conf_js(conf) + CRYPTO_JS + HUB_JS + '})();'
    page = '''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>CHEM99 주간 시황 보고서 아카이브</title>
<link rel="icon" type="image/png" sizes="192x192" href="assets/lam-sci-a-192.png">
<link rel="shortcut icon" href="assets/lam-sci-a.ico">
<link rel="apple-touch-icon" href="assets/lam-sci-a-180.png">
<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="#0C4270">
<style>
  body{margin:0;background:#f5f7fa;color:#1a1a1a;font-family:"Malgun Gothic","Apple SD Gothic Neo",Arial,sans-serif}
  .wrap{max-width:860px;margin:0 auto;padding:28px 18px 60px}
  .logo{display:block;height:46px;width:auto;margin:0 0 12px}
  h1{margin:0 0 6px;font-size:26px}
  .sub{color:#595959;font-size:13px;margin-bottom:22px;line-height:1.6}
  details.wk{background:#fff;border:1px solid #d9d9d9;border-radius:10px;margin-bottom:10px;padding:0 16px}
  summary{cursor:pointer;padding:14px 0;font-size:16px}
  .fr{color:#7f7f7f;font-size:12px;margin-left:8px}
  table{width:100%;border-collapse:collapse;margin:0 0 14px;font-size:14px}
  th{background:#000;color:#fff;font-weight:700;padding:7px 8px;text-align:left}
  td{padding:8px;border-bottom:1px solid #d9d9d9}
  td.pn{font-weight:700}
  a{color:#0c4270;font-weight:700;text-decoration:none}
  a:hover{text-decoration:underline}
  .na{color:#bfbfbf}
  .foot{margin-top:26px;font-size:12px;color:#7f7f7f;line-height:1.7}
  #relock{border:1px solid #bfbfbf;background:#fff;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer}
  [hidden]{display:none !important}
__LOCKCSS__
</style>
</head>
<body>
<div class="wrap">
  <img class="logo" src="assets/lam-sci-wordmark-ui.png" alt="LAM SCI">
  <h1>CHEM99 주간 시황 보고서 아카이브</h1>
  <div class="sub">卓创资讯(SCI99) 주보 번역 + 회사양식 HTML 보고서를 주차별(ISO 주차)로 보관합니다. 주차는 기준 금요일 기준이며 원문 회차(제NN기)와 다릅니다.</div>
__FORM__
  <div id="content" hidden>
  __BODY__
  <div class="foot"><button type="button" id="relock">다시 잠그기</button><br>사내 공유용입니다. 비밀번호는 탭을 닫으면 지워집니다.</div>
  </div>
</div>
<script>
__JS__
</script>
</body>
</html>
'''
    return (page.replace('__LOCKCSS__', LOCK_CSS).replace('__FORM__', form)
            .replace('__BODY__', body).replace('__JS__', js))


def build_index():
    """허브(index.html)와 archive/index.json 을 다시 만듭니다."""
    conf = load_conf()
    if conf is None:
        fail('잠금 설정(scripts/lock.json)이 없습니다. 먼저 "add" 또는 "lock"을 실행하세요.')
    weeks = scan()
    ARCHIVE.mkdir(exist_ok=True)
    (ARCHIVE / 'index.json').write_text(json.dumps(weeks, ensure_ascii=False, indent=2), encoding='utf-8')
    (ROOT / 'index.html').write_text(render_hub(weeks, conf), encoding='utf-8')
    print('허브 갱신 완료: %d개 주차' % len(weeks))


def main(argv):
    """명령행 분기."""
    if len(argv) >= 2 and argv[1] == 'build':
        build_index()
    elif len(argv) >= 3 and argv[1] == 'add':
        add_week(argv[2])
    elif len(argv) >= 2 and argv[1] == 'lock':
        lock_all()
    elif len(argv) >= 2 and argv[1] == 'passwd':
        change_password()
    else:
        print('사용법: python3 scripts/archive.py add <폴더> | lock | passwd | build')


if __name__ == '__main__':
    main(sys.argv)
