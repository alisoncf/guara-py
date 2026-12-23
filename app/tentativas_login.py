"""Limite de tentativas de senha (contra força bruta).

Depois de LOGIN_MAX_FALHAS senhas erradas para o mesmo e-mail em
LOGIN_JANELA_MINUTOS, o e-mail fica bloqueado por LOGIN_BLOQUEIO_MINUTOS:
nem a senha certa entra nesse tempo (senão o bloqueio diria ao atacante
quando acertou). Entrar com sucesso zera as falhas do e-mail.

Também há um limite por IP (LOGIN_MAX_FALHAS_POR_IP, contando falhas em
qualquer e-mail), contra quem tenta muitas contas. Ele só é ligado quando
o IP do cliente é confiável (SPARQL_PUBLICO_CONFIAR_X_FORWARDED_FOR=1, ver
app/limite_requisicoes.py): atrás do proxy, sem isso, todos os clientes
aparecem com o mesmo IP e um bloqueio por IP trancaria todo mundo.

A troca da própria senha (conferência da senha atual) usa o mesmo
mecanismo, por usuário.

Os contadores ficam na memória do processo: reiniciar a API os zera, e com
vários workers cada um conta separado.
"""
import os
import threading
import time
from collections import defaultdict, deque

from app.limite_requisicoes import CONFIAR_X_FORWARDED_FOR, ip_cliente


def _inteiro(nome, padrao):
    try:
        return max(1, int(os.getenv(nome, padrao)))
    except ValueError:
        return padrao


MAX_FALHAS = _inteiro('LOGIN_MAX_FALHAS', 5)
MAX_FALHAS_POR_IP = _inteiro('LOGIN_MAX_FALHAS_POR_IP', 30)
JANELA_SEGUNDOS = _inteiro('LOGIN_JANELA_MINUTOS', 15) * 60
BLOQUEIO_SEGUNDOS = _inteiro('LOGIN_BLOQUEIO_MINUTOS', 15) * 60


class ContadorFalhas:
    """Bloqueia uma chave por `bloqueio` segundos depois de `max_falhas`
    falhas dentro de `janela` segundos."""

    def __init__(self, max_falhas, janela=None, bloqueio=None, relogio=time.monotonic):
        self.max_falhas = max_falhas
        self.janela = janela or JANELA_SEGUNDOS
        self.bloqueio = bloqueio or BLOQUEIO_SEGUNDOS
        self._relogio = relogio
        self._falhas = defaultdict(deque)
        self._ate = {}
        self._lock = threading.Lock()

    def espera(self, chave):
        """Segundos até a chave ser liberada (0 se não está bloqueada)."""
        with self._lock:
            ate = self._ate.get(chave)
            if ate is None:
                return 0
            restante = ate - self._relogio()
            if restante <= 0:
                del self._ate[chave]
                return 0
            return int(restante) + 1

    def registrar_falha(self, chave):
        agora = self._relogio()
        with self._lock:
            falhas = self._falhas[chave]
            while falhas and agora - falhas[0] > self.janela:
                falhas.popleft()
            falhas.append(agora)
            if len(falhas) >= self.max_falhas:
                self._ate[chave] = agora + self.bloqueio
                falhas.clear()
            self._limpar(agora)

    def limpar(self, chave):
        with self._lock:
            self._falhas.pop(chave, None)
            self._ate.pop(chave, None)

    def _limpar(self, agora):
        # limpeza ocasional para os dicionários não crescerem sem limite
        if len(self._falhas) + len(self._ate) < 10_000:
            return
        for chave in [k for k, v in self._falhas.items()
                      if not v or agora - v[-1] > self.janela]:
            del self._falhas[chave]
        for chave in [k for k, ate in self._ate.items() if ate <= agora]:
            del self._ate[chave]


por_conta = ContadorFalhas(MAX_FALHAS)
por_ip = ContadorFalhas(MAX_FALHAS_POR_IP)


def _chave_conta(conta):
    return (conta or '').strip().casefold()


def espera(conta):
    """Segundos de bloqueio para essa conta (e-mail ou usuário) e para o IP
    da requisição; 0 se pode tentar."""
    segundos = por_conta.espera(_chave_conta(conta))
    if CONFIAR_X_FORWARDED_FOR:
        segundos = max(segundos, por_ip.espera(ip_cliente()))
    return segundos


def falhou(conta):
    por_conta.registrar_falha(_chave_conta(conta))
    if CONFIAR_X_FORWARDED_FOR:
        por_ip.registrar_falha(ip_cliente())


def acertou(conta):
    por_conta.limpar(_chave_conta(conta))


def mensagem(segundos):
    minutos = max(1, -(-segundos // 60))
    return (f'Muitas tentativas com senha errada. Tente de novo em {minutos} '
            f'minuto{"s" if minutos > 1 else ""}.')
