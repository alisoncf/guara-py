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

# Só ligue se o app estiver atrás de um proxy reverso confiável (nginx) que
# sobrescreve X-Forwarded-For; senão qualquer cliente forja o próprio IP e
# escapa do limite. O nome da variável vem do SPARQL público, o primeiro a
# usar o limite, e vale para todas as rotas.
CONFIAR_X_FORWARDED_FOR = os.getenv('SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR', '0') == '1'

JANELA_SEGUNDOS = 60


def ip_cliente():
    if CONFIAR_X_FORWARDED_FOR:
        encaminhado = request.headers.get('X-Forwarded-For', '')
        if encaminhado:
            # O Nginx ACRESCENTA o IP de quem o chamou ao que o cliente
            # mandou ($proxy_add_x_forwarded_for): o primeiro valor pode ser
            # forjado; o último é o que o Nginx viu.
            return encaminhado.split(',')[-1].strip()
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
