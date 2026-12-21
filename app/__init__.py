from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_cors import CORS
from dotenv import load_dotenv
from flasgger import Swagger
import os, ssl, requests
from urllib3.exceptions import InsecureRequestWarning

load_dotenv()

# Blueprints
from app.blueprints.classapi import classapi_app
from app.blueprints.objectapi import objectapi_app
from app.blueprints.acesso import acessoapp
from app.blueprints.repositorios import repo_app
from app.blueprints.upload import uploadapp
from app.blueprints.dimapi import dimapi_app
from app.blueprints.midiaapi import midiaapi_app
from app.blueprints.relationapi import relationapi_app
from app.blueprints.iaapi import iaapi_app
from app.blueprints.recomendacao_app import recomendacao_app
from app.blueprints.sparql_publico import sparql_publico_app
from app.blueprints.vocabularioapi import vocabularioapi_app
from app.blueprints.buscaia import buscaia_app


# Especificação OpenAPI mantida à mão, junto com a documentação.
OPENAPI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       'docs', 'openapi.yaml')


def swagger_ativo():
    """Swagger em /apidocs/: ligado no desenvolvimento e desligado em
    produção, onde o "Execute" gravaria nos dados reais. SWAGGER_ATIVO=1
    ou 0 força um ou outro."""
    valor = os.getenv('SWAGGER_ATIVO', '').strip().lower()
    if valor:
        return valor in ('1', 'true', 'sim', 'yes')
    return os.getenv('FLASK_ENV', 'production') == 'development'


def create_app():
    app = Flask(__name__)
    # Atrás do Nginx o back-end é servido em /api (o Nginx remove o
    # prefixo e envia X-Forwarded-Prefix). Com isso, url_for - usado pelo
    # Swagger UI para achar a especificação e os arquivos estáticos -
    # gera /api/... Só o prefixo é lido dos cabeçalhos.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=0, x_host=0, x_prefix=1)
    if swagger_ativo():
        app.config['SWAGGER'] = {'openapi': '3.0.3', 'uiversion': 3, 'title': 'Guará API'}
        Swagger(app, template_file=OPENAPI, parse=False)
    CORS(app, resources={
        # Endpoint SPARQL público, somente leitura e sem credenciais:
        # qualquer origem pode consultar (é o objetivo dele).
        r"/sparql/*": {"origins": "*", "methods": ["GET", "POST", "OPTIONS"],
                       "supports_credentials": False},
        r"/*": {"origins": [
        "https://localhost:9000", "http://localhost:9000",
        "https://localhost:8080", "http://localhost:8080",
        "https://guara.ueg.br",
    ]}})

    app.config['UPLOAD_FOLDER'] = '/var/www/imagens'
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
    app.config['ALLOWED_EXTENSIONS'] = {
        'jpg', 'jpeg', 'png', 'gif', 'webp',
        'mp4', 'mov', 'avi', 'webm',
        'mp3', 'wav', 'ogg',
        'pdf', 'doc', 'docx', 'odt',
        'xls', 'xlsx', 'ppt', 'pptx', 'csv',
    }

    # Blueprints
    app.register_blueprint(classapi_app, url_prefix='/classapi')
    app.register_blueprint(objectapi_app, url_prefix='/fis')
    app.register_blueprint(acessoapp, url_prefix='/acesso')
    app.register_blueprint(repo_app, url_prefix='/repositorios')
    app.register_blueprint(uploadapp, url_prefix='/uploadapi')
    app.register_blueprint(dimapi_app, url_prefix='/dim')
    app.register_blueprint(midiaapi_app, url_prefix='/midias')
    app.register_blueprint(relationapi_app, url_prefix='/relation')
    app.register_blueprint(iaapi_app, url_prefix='/ia')
    app.register_blueprint(recomendacao_app, url_prefix='/recomendacao')
    app.register_blueprint(sparql_publico_app, url_prefix='/sparql')
    app.register_blueprint(vocabularioapi_app, url_prefix='/vocabulario')
    app.register_blueprint(buscaia_app, url_prefix='/busca')

    
    

    @app.route('/')
    def health_check():
        return {'status': 'ok', 'service': 'guara-py'}, 200

    # Ambiente
    environment = os.getenv('FLASK_ENV', 'production')
    cert_path = os.getenv('SSL_CERT_PATH', 'C:/home/certificado/cert.pem')
    key_path = os.getenv('SSL_KEY_PATH', 'C:/home/certificado/key.pem')
    if environment != 'development' and os.path.exists(cert_path) and os.path.exists(key_path):
        requests.packages.urllib3.disable_warnings(InsecureRequestWarning)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert_path, key_path)
        app.config['SSL_CONTEXT'] = context

    return app
