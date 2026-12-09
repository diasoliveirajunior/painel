# Ajudante da TV 2 (Google TV) para o painel Casa.
# Roda no Termux do tablet e escuta só em 127.0.0.1 (nada sai para a rede, exceto o comando para a TV).
# O painel (https://diasoliveirajunior.github.io/painel/) chama este ajudante; ele repassa à TV por ADB.
import hashlib, json, os, re, secrets, socket, subprocess, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

VERSAO = 4
PORTA = 8765
# Atualização pela internet: só deste endereço fixo (site do painel, HTTPS do GitHub).
URL_ATUALIZA = 'https://diasoliveirajunior.github.io/painel/ajudante/'
ORIGEM = 'https://diasoliveirajunior.github.io'
CASA = os.path.expanduser('~')
ARQ_TOKEN = os.path.join(CASA, '.tv_token')
ARQ_IP = os.path.join(CASA, '.tv_ip')
ARQ_MAC = os.path.join(CASA, '.tv_mac')

def ler(arq, padrao=''):
    try:
        return open(arq).read().strip() or padrao
    except OSError:
        return padrao

if not os.path.exists(ARQ_TOKEN):
    open(ARQ_TOKEN, 'w').write(secrets.token_hex(12))
    os.chmod(ARQ_TOKEN, 0o600)
TOKEN = ler(ARQ_TOKEN)

def alvo():
    ip = ler(ARQ_IP, '192.168.15.5')
    return ip if ':' in ip else ip + ':5555'

trava = threading.Lock()

PAGINA_MACRODECK = r'''<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Macro Deck</title>
<style>
  html, body { margin: 0; height: 100%; background: #0a0a0a; color: #e8e8e8;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  .box { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 18px; }
  .anel { width: 64px; height: 64px; border-radius: 50%; border: 5px solid #222; border-top-color: #e8e8e8;
    animation: gira 1s linear infinite; }
  @keyframes gira { to { transform: rotate(360deg); } }
  h1 { font-size: 22px; font-weight: 600; margin: 0; }
  p { margin: 0; color: #8a8a8a; font-size: 15px; text-align: center; max-width: 80%; }
</style>
</head>
<body>
<div class="box">
  <div class="anel" id="anel"></div>
  <h1 id="titulo">Procurando o notebook…</h1>
  <p id="detalhe">Testando as redes conhecidas</p>
</div>
<script>
// Porta do Macro Deck no notebook
const PORTA = 8193;

// 1) Endereços já conhecidos (testados primeiro, é o caminho rápido)
const CONHECIDOS = [
  '192.168.1.106',   // casa (Jr&Dri)
  '192.168.15.11',   // casa da família (BEJDJOJR)
];

// 2) Redes varridas inteiras (.2 a .254) se nenhum conhecido responder
const REDES = [
  '192.168.1',    // casa
  '192.168.15',   // casa da família
  '192.168.0',    // roteadores comuns
  '192.168.43',   // hotspot de celular Android
  '172.20.10',    // hotspot de iPhone
];

const TEMPO = 1500;     // ms de espera por endereço
const LOTE = 48;        // quantos endereços testados ao mesmo tempo
const $ = id => document.getElementById(id);

function testa(ip) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), TEMPO);
  return fetch(`http://${ip}:${PORTA}/`, { mode: 'no-cors', cache: 'no-store', signal: ctl.signal })
    .then(() => ip)
    .finally(() => clearTimeout(t));
}

// Resolve com o primeiro IP que responder; rejeita se nenhum responder
function primeiro(ips) {
  return new Promise((ok, falha) => {
    let restantes = ips.length;
    if (!restantes) return falha();
    ips.forEach(ip => testa(ip).then(ok, () => { if (--restantes === 0) falha(); }));
  });
}

async function varre(rede) {
  for (let i = 2; i <= 254; i += LOTE) {
    const ips = [];
    for (let j = i; j < i + LOTE && j <= 254; j++) ips.push(`${rede}.${j}`);
    try { return await primeiro(ips); } catch (e) { /* próximo lote */ }
  }
  throw new Error('nada');
}

function abre(ip) {
  try { localStorage.setItem('macrodeck_ip', ip); } catch (e) {}
  $('titulo').textContent = 'Notebook encontrado';
  $('detalhe').textContent = ip;
  location.replace(`http://${ip}:${PORTA}/`);
}

async function procura() {
  let ultimo = null;
  try { ultimo = localStorage.getItem('macrodeck_ip'); } catch (e) {}
  const rapidos = [...new Set([ultimo, ...CONHECIDOS].filter(Boolean))];

  $('titulo').textContent = 'Procurando o notebook…';
  $('detalhe').textContent = 'Testando as redes conhecidas';
  try { return abre(await primeiro(rapidos)); } catch (e) {}

  for (const rede of REDES) {
    $('detalhe').textContent = `Procurando na rede ${rede}.x`;
    try { return abre(await varre(rede)); } catch (e) {}
  }

  $('titulo').textContent = 'Notebook não encontrado';
  $('detalhe').textContent = 'Confira se o Macro Deck está aberto e se o notebook está no mesmo Wi-Fi. Tentando de novo em 10 s…';
  setTimeout(procura, 10000);
}

// ?atalho: não procura; volta o endereço para o normal para o atalho da tela inicial apontar para a busca.
if (new URLSearchParams(location.search).has('atalho')) {
  history.replaceState(null, '', location.pathname);
  $('anel').style.display = 'none';
  $('titulo').textContent = 'Criar atalho do Macro Deck';
  $('detalhe').textContent = 'No menu do Chrome (⋮), toque em "Adicionar à tela inicial". Depois, o atalho sempre procura o notebook sozinho.';
} else {
  procura();
}
</script>
</body>
</html>
'''

def baixa(nome, tempo=20):
    with urllib.request.urlopen(URL_ATUALIZA + nome + '?t=' + str(int(time.time())), timeout=tempo) as r:
        return r.read()

def atualiza():
    # Baixa a versão publicada, confere tamanho/assinatura (sha256) e se o código é Python válido;
    # guarda a anterior em ~/tv_ajudante.anterior.py para poder voltar.
    try:
        info = json.loads(baixa('versao.json'))
        nova = int(info['versao'])
        if nova == VERSAO:
            return True, 'já está na versão mais nova', nova
        codigo = baixa('tv_ajudante.py')
        if hashlib.sha256(codigo).hexdigest() != info['sha256']:
            return False, 'arquivo baixado não confere — tente de novo', None
        compile(codigo, 'tv_ajudante.py', 'exec')
        destino = os.path.abspath(__file__)
        try:
            open(os.path.join(CASA, 'tv_ajudante.anterior.py'), 'wb').write(open(destino, 'rb').read())
        except OSError:
            pass
        open(destino + '.novo', 'wb').write(codigo)
        os.replace(destino + '.novo', destino)
        return True, 'atualizado para a versão %d' % nova, nova
    except Exception as e:
        return False, 'sem internet ou site fora do ar (%s)' % type(e).__name__, None

def reinicia():
    time.sleep(1)            # deixa a resposta chegar ao app
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

def adb(*args, tempo=8):
    try:
        r = subprocess.run(['adb', *args], capture_output=True, text=True, timeout=tempo)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, 'tempo esgotado'

def conectada():
    _, out = adb('devices')
    return any(l.startswith(alvo()) and l.endswith('device') for l in out.splitlines())

def ao_alcance(seg=1.5):
    # Teste rápido: a porta da TV responde? (longe de casa ou TV em sono profundo -> não)
    ip, _, porta = alvo().partition(':')
    try:
        socket.create_connection((ip, int(porta or 5555)), timeout=seg).close()
        return True
    except OSError:
        return False

def garante():
    if conectada():
        return True, 'ok'
    if not ao_alcance():
        return False, 'TV fora de alcance (desligada ou em outra rede)'
    # Conexão presa (TV dormiu e voltou): "already connected" mas sem responder -> desfaz e refaz.
    adb('disconnect', alvo(), tempo=4)
    _, out = adb('connect', alvo(), tempo=6)
    # A primeira conexão (ex.: logo após reiniciar) leva alguns segundos para a TV confirmar a chave.
    for _ in range(8):
        if conectada():
            return True, 'ok'
        time.sleep(0.5)
    if 'unauthorized' in out or 'failed to authenticate' in out:
        return False, 'autorize na TV'
    return False, out or 'sem resposta'

def guarda_mac():
    # Anota o endereço físico da TV (uma vez) para poder acordá-la pela rede depois.
    if ler(ARQ_MAC):
        return
    _, out = adb('-s', alvo(), 'shell', 'cat /sys/class/net/wlan0/address /sys/class/net/eth0/address 2>/dev/null', tempo=5)
    macs = [m for m in re.findall(r'([0-9a-f]{2}(?::[0-9a-f]{2}){5})', out.lower()) if m != '00:00:00:00:00:00']
    if macs:
        open(ARQ_MAC, 'w').write(' '.join(macs))

def acorda():
    # Wake-on-LAN: "pacote mágico" para cada endereço físico anotado da TV.
    macs = ler(ARQ_MAC).split()
    if not macs:
        return False
    ip = alvo().split(':')[0]
    rede = '.'.join(ip.split('.')[:3]) + '.255'
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    for mac in macs:
        pacote = bytes([255]) * 6 +bytes.fromhex(mac.replace(':', '')) * 16
        for _ in range(3):
            for destino in ('255.255.255.255', rede, ip):
                for porta in (9, 7):
                    try:
                        s.sendto(pacote, (destino, porta))
                    except OSError:
                        pass
            time.sleep(0.2)
    s.close()
    return True

def shell(cmd):
    with trava:
        ok, msg = garante()
        if not ok:
            return False, msg
        code, out = adb('-s', alvo(), 'shell', cmd)
        return code == 0, out

# Teclas permitidas (nomes curtos -> códigos Android)
TECLAS = {
    'power': 'KEYCODE_POWER', 'home': 'KEYCODE_HOME', 'back': 'KEYCODE_BACK',
    'up': 'KEYCODE_DPAD_UP', 'down': 'KEYCODE_DPAD_DOWN', 'left': 'KEYCODE_DPAD_LEFT',
    'right': 'KEYCODE_DPAD_RIGHT', 'ok': 'KEYCODE_DPAD_CENTER',
    'volup': 'KEYCODE_VOLUME_UP', 'voldown': 'KEYCODE_VOLUME_DOWN', 'mute': 'KEYCODE_VOLUME_MUTE',
    # 'avançar/voltar' de mídia ficaram de fora: num teste a TV entrou em espera no mesmo segundo.
    'play': 'KEYCODE_MEDIA_PLAY_PAUSE',
    'chup': 'KEYCODE_CHANNEL_UP', 'chdown': 'KEYCODE_CHANNEL_DOWN', 'input': 'KEYCODE_TV_INPUT',
    'settings': 'KEYCODE_SETTINGS', 'menu': 'KEYCODE_MENU',
    'del': 'KEYCODE_DEL', 'enter': 'KEYCODE_ENTER', 'search': 'KEYCODE_SEARCH',
}

def pacote_valido(p):
    return 0 < len(p) < 120 and all(c.isalnum() or c in '._' for c in p)

# ---------- vídeo tocando (sessão de mídia do Android) ----------
ESTADOS = {'1': 'parado', '2': 'pausado', '3': 'tocando', '4': 'avançando', '5': 'voltando', '6': 'carregando'}

# Cada app marca a hora da sessão no seu próprio relógio (o YouTube usa um diferente do sistema).
# Quando vemos a marca mudar (tocar/pausar/pular), sabemos que aconteceu "agora" e calibramos o relógio daquele app.
_ultima = {}   # app -> última marca vista
_calib = {}    # app -> diferença entre o relógio da TV e o do app

def midia(bruto=False):
    ok, out = shell('cat /proc/uptime; dumpsys media_session; dumpsys activity activities | grep -m1 topResumedActivity; true')
    if not ok:
        return {'ok': False, 'msg': out}
    agora = float(out.split()[0]) * 1000 if out[:1].isdigit() else 0
    topo = re.search(r'topResumedActivity=\S+ \S+ ([\w.]+)/', out)
    res = {'ok': True, 'app': topo.group(1) if topo else None, 'estado': None, 'pos': None, 'dur': None, 'titulo': None}
    # Cada sessão começa numa linha "pacote/tag (userId=0)"; pega a ativa que está tocando ou pausada.
    blocos = re.split(r'\n\s{4}(?=\S+ \(userId=\d+\)\s*\n)', out)
    melhor = None
    for b in blocos:
        st = re.search(r'state=PlaybackState \{state=\w*\(?(\d+)\)?, position=(-?\d+),.*?speed=([\d.]+), updated=(\d+)', b)
        pk = re.search(r'package=([\w.]+)', b)
        if not st or not pk or st.group(1) not in ('2', '3', '6'):
            continue
        ativo = 'active=true' in b
        if melhor is None or (ativo and not melhor[0]) or (st.group(1) == '3' and melhor[1].group(1) != '3'):
            melhor = (ativo, st, pk.group(1), b)
    if melhor:
        _, st, pk, b = melhor
        pos = int(st.group(2))
        upd = int(st.group(4))
        if pk in _ultima and _ultima[pk] != upd and agora:
            _calib[pk] = agora - upd
        _ultima[pk] = upd
        if st.group(1) == '3':
            if pk in _calib:
                pos += int(max(0, agora - _calib[pk] - upd) * float(st.group(3)))
            elif agora and 0 <= agora - upd < 6 * 3600 * 1000:
                pos += int(max(0, agora - upd) * float(st.group(3)))   # relógio normal do sistema
            else:
                pos = None   # ainda sem calibrar: mostra --:-- até o próximo tocar/pausar/pular
        dur = re.search(r'(?:DURATION|duration)[=:]\s*(\d+)', b)
        tit = re.search(r'description=([^,\n]+)', b)
        res.update(estado=ESTADOS.get(st.group(1)), pos=None if pos is None else max(pos, 0),dur=int(dur.group(1)) if dur else None,
                   titulo=tit.group(1).strip() if tit and tit.group(1).strip() != 'null' else None, sessao=pk)
    if bruto:
        res['bruto'] = out[-6000:]
    return res

def limpa_texto(t):
    # Só letras sem acento, números e espaço: o "input text" da TV não aceita acentos e isso evita truques no comando.
    import unicodedata
    t = unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9 ]', '', t)[:80].strip()

# Quanto cada toque de seta pula, por app (medido na TV). Os demais: 10 s.
PASSO = {'com.google.android.youtube.tv': 5}

PESQUISA = {
    'youtube': ('com.google.android.youtube.tv', 'https://www.youtube.com/results?search_query={q}'),
    'netflix': ('com.netflix.ninja', 'nflx://www.netflix.com/search?q={q}'),
}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def cabecalhos(self, code=200):
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', ORIGEM)
        self.send_header('Access-Control-Allow-Headers', 'X-Token')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.end_headers()

    def responde(self, dados, code=200):
        self.cabecalhos(code)
        self.wfile.write(json.dumps(dados).encode())

    def do_OPTIONS(self):
        self.cabecalhos(204)

    def do_GET(self):
        self.trata()

    def do_POST(self):
        self.trata()

    def trata(self):
        if self.path.split('?')[0] == '/macrodeck':
            # Página que procura o notebook com o Macro Deck nas redes conhecidas (sem chave: não mexe na TV).
            corpo = PAGINA_MACRODECK.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(corpo)))
            self.end_headers()
            return self.wfile.write(corpo)
        if self.headers.get('Origin', ORIGEM) != ORIGEM or self.headers.get('X-Token') != TOKEN:
            return self.responde({'ok': False, 'erro': 'não autorizado'}, 403)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == '/status':
            with trava:
                ok, msg = garante()
            ligada = None
            if ok:
                guarda_mac()
                _, w = adb('-s', alvo(), 'shell', 'dumpsys power | grep -m1 mWakefulness', tempo=5)
                ligada = 'Awake' in w if 'mWakefulness' in w else None
            return self.responde({'ok': ok, 'msg': msg, 'tv': alvo(), 'ligada': ligada, 'versao': VERSAO})
        if u.path == '/versao':
            return self.responde({'ok': True, 'versao': VERSAO})
        if u.path == '/atualizar':
            ok, msg, nova = atualiza()
            self.responde({'ok': ok, 'msg': msg, 'versao': nova or VERSAO})
            if ok and nova and nova != VERSAO:
                threading.Thread(target=reinicia, daemon=True).start()
            return
        if u.path == '/key' and q.get('k') == 'power':
            with trava:
                ok, msg = garante()
            if not ok:
                # TV em espera e fora da rede: tenta acordar pela rede e espera ela voltar.
                if not acorda():
                    return self.responde({'ok': False, 'msg': 'TV fora da rede (desligada?)'})
                for _ in range(12):
                    time.sleep(2)
                    with trava:
                        ok, msg = garante()
                    if ok:
                        break
                if not ok:
                    return self.responde({'ok': False, 'msg': 'TV não acordou pela rede'})
                _, w = adb('-s', alvo(), 'shell', 'dumpsys power | grep -m1 mWakefulness', tempo=5)
                if 'Awake' in w:
                    return self.responde({'ok': True, 'msg': 'ligada'})
        if u.path == '/key' and q.get('k') in TECLAS:
            ok, msg = shell('input keyevent ' + TECLAS[q['k']])
            return self.responde({'ok': ok, 'msg': msg})
        if u.path == '/app' and pacote_valido(q.get('p', '')):
            ok, msg = shell('monkey -p %s -c android.intent.category.LEANBACK_LAUNCHER 1' % q['p'])
            if not ok or 'No activities found' in msg:
                ok, msg = shell('monkey -p %s -c android.intent.category.LAUNCHER 1' % q['p'])
            return self.responde({'ok': ok, 'msg': msg[-200:]})
        if u.path == '/tela':
            # Foto da tela da TV (para conferir o que está aparecendo). Vídeo protegido sai preto.
            import base64
            with trava:
                ok, msg = garante()
                if not ok:
                    return self.responde({'ok': False, 'msg': msg})
                try:
                    r = subprocess.run(['adb', '-s', alvo(), 'exec-out', 'screencap -p'], capture_output=True, timeout=15)
                except subprocess.TimeoutExpired:
                    return self.responde({'ok': False, 'msg': 'tempo esgotado'})
            img = r.stdout
            i = img.find(bytes([0x89]) + b'PNG')   # a TV escreve uma linha de aviso antes da imagem
            img = img[i:] if i >= 0 else b''
            return self.responde({'ok': bool(img), 'png': base64.b64encode(img).decode()})
        if u.path == '/diag':
            # Só leitura: por que a TV dormiu/acordou (registro de energia) e os tempos de desligamento automático.
            with trava:
                garante()
            code, out = adb('-s', alvo(), 'shell', "logcat -d -t 6000 -v time -b system,events | grep -iE 'PowerManagerService|goToSleep|wakeUp|KEYCODE_POWER|KEYCODE_MEDIA|Sleep reason|attentive|sleep_?timer|no_?signal|auto_?off' | tail -40; "
                            "echo ==; settings get secure attentive_timeout; settings get system screen_off_timeout; settings get secure sleep_timeout; true", tempo=40)
            return self.responde({'ok': code == 0, 'log': out[-6000:]})
        if u.path == '/midia':
            return self.responde(midia(q.get('bruto') == '1'))
        if u.path == '/pular':
            # Pula s segundos (múltiplos de 10) com as setas do controle, como no controle original.
            try:
                s = max(-1800, min(1800, int(q.get('s', '10'))))
            except ValueError:
                return self.responde({'ok': False, 'msg': 'valor inválido'})
            # Só com o vídeo TOCANDO: pausado, o YouTube mostra os botões (gostei/não gostei…) e as setas
            # andariam entre eles — o OK de confirmação apertaria um botão. Por segurança, não fazemos nada.
            m0 = midia()
            if m0.get('estado') != 'tocando':
                return self.responde({'ok': False, 'msg': 'dê play no vídeo para pular'})
            passo = PASSO.get(m0.get('sessao') or '', 10)   # segundos por toque de seta naquele app
            meta = m0["pos"] + s * 1000 if m0.get("pos") is not None else None
            falta, rodadas, total = s, 0, 0
            while rodadas < 3:
                tecla = '22' if falta > 0 else '21'
                n = max(1, min(120, round(abs(falta) / passo)))
                t0 = time.time()
                # Até 6 toques de uma vez; com uma pausa entre os grupos o YouTube não descarta nenhum.
                grupos = ['input keyevent ' + ' '.join([tecla] * min(6, n - i)) for i in range(0, n, 6)]
                ok, msg = shell('; sleep 0.4; '.join(grupos))
                if not ok:
                    return self.responde({'ok': False, 'msg': msg[-200:]})
                total += n
                # Tocando, as setas abrem a "prévia" do YouTube (pausa) e ela espera OK; pode levar até ~3 s.
                # Se continuou tocando (o app pulou direto, ou as setas só moveram o cursor), não aperta OK.
                m1 = {}
                for _ in range(6):
                    time.sleep(0.6)
                    m1 = midia()
                    if m1.get('estado') == 'pausado':
                        break
                if m1.get('estado') != 'pausado':
                    if rodadas == 0 and m0.get('pos') is not None and m1.get('pos') is not None:
                        if abs(m1['pos'] - (m0['pos'] + (time.time() - t0) * 1000)) < 4000:
                            return self.responde({'ok': False, 'msg': 'não pulou: botões do app na tela — toque em Voltar e tente de novo'})
                    break
                shell('input keyevent KEYCODE_DPAD_CENTER')
                rodadas += 1
                time.sleep(0.8)
                m2 = midia()   # vê a mudança logo (calibra o relógio do app) e confere onde parou
                if meta is None or m2.get("pos") is None or m2.get('estado') != 'tocando':
                    break
                falta = round((meta - m2["pos"]) / 1000)
                if abs(falta) < 8:   # perto o bastante; corrige se ficou longe (o YouTube às vezes "come" toques)
                    break
                time.sleep(2.5)      # espera a barra do YouTube sumir; com ela na tela as setas não abrem a prévia
                meta += 3300         # o vídeo andou enquanto esperávamos
            return self.responde({'ok': True, 'passos': total, 'rodadas': rodadas})
        if u.path == '/texto':
            t = limpa_texto(q.get('t', ''))
            if not t:
                return self.responde({'ok': False, 'msg': 'texto vazio'})
            ok, msg = shell("input text '%s'" % t.replace(' ', '%s'))
            return self.responde({'ok': ok, 'msg': msg[-200:], 'enviado': t})
        if u.path == '/pesquisa':
            t = limpa_texto(q.get('q', ''))
            a = q.get('a', 'google')
            if not t:
                return self.responde({'ok': False, 'msg': 'texto vazio'})
            if a in PESQUISA:
                pk, url = PESQUISA[a]
                ok, msg = shell("am start -a android.intent.action.VIEW -d '%s' %s" % (url.format(q=t.replace(' ', '%20')), pk))
            else:
                ok, msg = shell("am start -a android.search.action.GLOBAL_SEARCH --es query '%s'" % t)
            ok = ok and 'Error' not in msg
            return self.responde({'ok': ok, 'msg': msg[-200:], 'enviado': t})
        if u.path == '/apps':
            # Apps que aparecem na tela inicial da TV (inclui os de fábrica, como YouTube e Netflix).
            ok, msg = shell('cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.LEANBACK_LAUNCHER')
            pk = set(re.findall(r'^\s*([A-Za-z][\w.]+)/', msg, re.M)) | set(re.findall(r'packageName=([A-Za-z][\w.]+)', msg))
            ok3, msg3 = shell('pm list packages -3')
            pk |= {l.split(':', 1)[1].strip() for l in msg3.splitlines() if l.startswith('package:')}
            return self.responde({'ok': ok or ok3, 'apps': sorted(pk)})
        return self.responde({'ok': False, 'erro': 'comando desconhecido'}, 404)

if __name__ == '__main__':
    adb('start-server', tempo=15)
    ThreadingHTTPServer(('127.0.0.1', PORTA), H).serve_forever()
