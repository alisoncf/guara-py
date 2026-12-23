"""Regra das senhas novas (RN02.06).

Vale para a troca da própria senha, a redefinição pelo adm e o cadastro
de usuário. Pede tamanho e recusa senhas óbvias, sem exigir combinação de
tipos de caractere (orientação do NIST SP 800-63B). O front repete a
mesma regra em src/services/api-senha.ts: mude os dois juntos.
"""
import re
import unicodedata

SENHA_MINIMA = 10
SENHA_MAXIMA = 128

# Senhas comuns, já normalizadas (minúsculas, sem acento, só letras e
# números). A comparação é feita com a senha normalizada, então
# "Deus é fiel!" cai em "deusefiel".
SENHAS_COMUNS = frozenset("""
1234567890 0123456789 0987654321 9876543210 12345678910 123456789012
1111111111 0000000000 1234512345 1122334455 1q2w3e4r5t qwertyuiop
qwerty1234 qwerty12345 asdfghjkl1 asdfghjkla zxcvbnm123 abcdefghij
abcd123456 abc1234567 a123456789 password12 password123 password1234
passw0rd12 senha12345 senha123456 senha1234567 minhasenha minhasenha1
minhasenha123 mudar12345 mudarsenha alterar123 trocar1234 admin12345
admin123456 administrador administrator iloveyou12 teamo12345 brasil1234
brasil12345 flamengo123 corinthians palmeiras1 saopaulo123 deusefiel
jesuscristo welcome123 bemvindo123 letmein123 changeme12 goiania123
goias12345 universidade ueg1234567
""".split())

TERMOS_PROIBIDOS = ('guara',)


def normalizar(texto):
    """Minúsculas, sem acento, só letras e números."""
    texto = unicodedata.normalize('NFKD', texto or '')
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r'[^0-9a-z]', '', texto.casefold())


def problema_senha(senha, email='', username='', senha_atual=None):
    """Mensagem se a senha nova não serve; None se serve."""
    if not isinstance(senha, str) or len(senha) < SENHA_MINIMA:
        return f'A senha nova precisa ter pelo menos {SENHA_MINIMA} caracteres.'
    if len(senha) > SENHA_MAXIMA:
        return f'A senha nova pode ter no máximo {SENHA_MAXIMA} caracteres.'
    if not senha.strip():
        return 'A senha nova não pode ser só espaços.'
    if senha_atual is not None and senha == senha_atual:
        return 'A senha nova precisa ser diferente da atual.'

    normal = normalizar(senha)
    if normal in SENHAS_COMUNS or len(set(normal)) < 4:
        return 'Essa senha é fácil de adivinhar. Use uma frase de três ou quatro palavras.'

    pessoais = [normalizar(email), normalizar((email or '').split('@')[0]), normalizar(username)]
    if any(p and len(p) >= 4 and p in normal for p in pessoais):
        return 'A senha não pode conter o seu e-mail ou nome de usuário.'
    if any(t in normal for t in TERMOS_PROIBIDOS):
        return 'A senha não pode conter "guará".'
    return None
