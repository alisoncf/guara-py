"""Limite de requisições por IP, numa janela deslizante de 60 segundos.

Usado pelas rotas públicas que custam caro: o SPARQL público
(app/blueprints/sparql_publico.py) e a busca em linguagem natural
(app/blueprints/buscaia.py). Cada rota tem o seu contador.

O contador fica na memória do processo: com mais de um processo (vários
workers), cada um conta separado.
"""
import os
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import jsonify, request

# Só ligue se o app estiver atrás de proxies reversos confiáveis que
# acrescentam o IP de quem os chamou ao X-Forwarded-For; senão qualquer
# cliente forja o próprio IP e escapa do limite. O nome da variável vem do
# SPARQL público, o primeiro a usar o limite, e vale para todas as rotas.
CONFIAR_X_FORWARDED_FOR = os.getenv('SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR', '0') == '1'

# Quantos proxies confiáveis acrescentam um IP ao X-Forwarded-For antes da
# API. Em produção são 2: o Apache do host (HTTPS) põe o IP do visitante e o
# Nginx do front põe o do Apache. O IP do cliente é o N-ésimo a partir do
# fim; os anteriores vieram do cliente e podem ser forjados.
try:
    PROXIES_CONFIAVEIS = max(1, int(os.getenv('PROXIES_CONFIAVEIS', '1')))
except ValueError:
    PROXIES_CONFIAVEIS = 1

JANELA_SEGUNDOS = 60


def ip_cliente():
    if CONFIAR_X_FORWARDED_FOR:
        ips = [ip.strip() for ip in request.headers.get('X-Forwarded-For', '').split(',') if ip.strip()]
        if ips:
            # Lista mais curta que o esperado: o primeiro é o mais próximo
            # do cliente que algum proxy confiável viu.
            return ips[-PROXIES_CONFIAVEIS] if len(ips) >= PROXIES_CONFIAVEIS else ips[0]
    return request.remote_addr or 'desconhecido'


class LimitePorIP:
    """Até `por_minuto` requisições por IP a cada 60 segundos."""

    def __init__(self, por_minuto):
        self.por_minuto = por_minuto
        self._janelas = defaultdict(deque)
        self._lock = threading.Lock()

    def permitir(self, ip):
        agora = time.monotonic()
        with self._lock:
            janela = self._janelas[ip]
            while janela and agora - janela[0] > JANELA_SEGUNDOS:
                janela.popleft()
            if len(janela) >= self.por_minuto:
                return False
            janela.append(agora)
            # limpeza ocasional para o dicionário não crescer sem limite
            if len(self._janelas) > 10_000:
                for chave in [k for k, v in self._janelas.items() if not v]:
                    del self._janelas[chave]
            return True

    def mensagem(self):
        return f'Limite de {self.por_minuto} requisições por minuto excedido.'


def limitar(limite):
    """Decorador de rota: 429 com Retry-After quando o IP passa do limite."""
    def decorador(f):
        @wraps(f)
        def rota(*args, **kwargs):
            if not limite.permitir(ip_cliente()):
                resposta = jsonify({'error': 'Too many requests', 'message': limite.mensagem()})
                resposta.headers['Retry-After'] = str(JANELA_SEGUNDOS)
                return resposta, 429
            return f(*args, **kwargs)
        return rota
    return decorador
