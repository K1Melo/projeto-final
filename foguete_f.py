"""
MISSÃO LUA
Jogo 2D de gerenciamento de combustível e estágios (Python + Pygame)

Instalação:  pip install pygame
Execução:    python3 foguete_f.py
"""

# IMPORTAÇÕES
import json
import math
import os
import random
import sys
from datetime import datetime

import pygame

# CONSTANTES DO JOGO

# --- configurações de tela ---
LARGURA, ALTURA = 960, 720
QUADROS_POR_SEGUNDO = 60
Y_FOGUETE = 540          # linha fixa onde o foguete fica durante o voo
Y_CHAO_LUA = 650         # altura do chão na tela de pouso

# --- configurações do mundo ---
ALTITUDE_ATMOSFERA = 1000    # altitude em que a atmosfera termina
ALTITUDE_LUA = 15000          # altitude em que começa a aproximação da Lua

GRAVIDADE_TERRA = 10.0
GRAVIDADE_LUA = 3.0
CONSUMO_BASE = 8.0            # combustível/s com motor a 100% na atmosfera

# características de cada estágio (índice 0 = primeiro estágio)
MASSA_SECA_ESTAGIO = [46, 30, 18]        # massa sem combustível
CAPACIDADE_COMBUSTIVEL = [48, 33, 23]    # capacidade de combustível
EMPUXO_ESTAGIO = [2500, 1400, 700]       # empuxo bruto do motor
MASSA_COMBUSTIVEL = 0.55                  # massa por unidade de combustível

# --- parâmetros da atmosfera ---
FORCA_VENTO = 150                 # amplitude máxima do vento lateral (px/s)
COEFICIENTE_ARRASTO = 0.0015      # coeficiente de arrasto aerodinâmico
ARRASTO_ESPACO = 0.03             # arrasto no espaço (força usar os 3 estágios)
LIMITE_PRESSIONAMENTO = 4000      # pressão em que aparece o aviso MAX Q
LIMITE_DANO_PRESSAO = 8000        # pressão em que o casco começa a tomar dano
INTENSIDADE_TURBULENCIA = 35      # tremor vertical dentro das nuvens

# nuvens: tuplas (altitude, espessura, quantidade)
CAMADAS_NUVENS = [
    (220, 90, 5),
    (480, 120, 6),
    (720, 100, 4),
]

# CATEGORIAS DE MELHORIA E CARTAS DE BÔNUS

CATEGORIAS = ["combustivel", "motor", "escudo", "carga"]
NOMES_CATEGORIAS = {
    "combustivel": "Combustível",
    "motor": "Motores mais fortes",
    "escudo": "Escudo",
    "carga": "Carga extra"
}
DESCRICOES_CATEGORIAS = {
    "combustivel": "+15% de combustível por ponto",
    "motor": "+10% de empuxo por ponto",
    "escudo": "+12 de resistência do casco por ponto",
    "carga": "+150 pts na entrega, mas pesa +3 por ponto"
}

# cartas: (nome, descrição, chave do modificador, valor, modo de aplicação)
CARTAS = [
    ("Ponto Extra", "+1 ponto para distribuir", "pontos", 1, "add"),
    ("Dois Pontos Extras", "+2 pontos para distribuir", "pontos", 2, "add"),
    ("Tanques Reforçados", "+12% de capacidade de combustível",
     "capacidade_combustivel", 1.12, "mul"),
    ("Motores Eficientes", "-15% no consumo de combustível",
     "consumo", 0.85, "mul"),
    ("Casco de Titânio", "+20 de resistência do casco", "vida", 20, "add"),
    ("Propulsores Turbo", "+10% de empuxo", "empuxo", 1.10, "mul"),
    ("RCS Otimizado", "-40% de custo para manobrar de lado",
     "controle_lateral", 0.6, "mul"),
    ("Carga Valiosa", "Carga extra vale +50% de pontos",
     "valor_carga", 1.5, "mul"),
    ("Estágios Leves", "-10% da massa seca dos estágios",
     "massa_seca", 0.9, "mul"),
]

# --- configuração do arquivo de histórico ---
ARQUIVO_HISTORICO = "historico_missao_lua.json"
MAXIMO_HISTORICO = 200
HISTORICO_VISIVEL = 12


# FUNÇÕES UTILITÁRIAS

def novos_modificadores():
    """Cria um dicionário zerado com todos os modificadores que podem ser
    acumulados ao longo das rodadas (bônus das cartas)."""
    return {
        "pontos": 0,
        "capacidade_combustivel": 1.0,
        "consumo": 1.0,
        "vida": 0,
        "empuxo": 1.0,
        "controle_lateral": 1.0,
        "valor_carga": 1.0,
        "massa_seca": 1.0,
    }


def limitar(valor, minimo, maximo):
    """Usado para manter grandezas físicas em faixas válidas."""
    return max(minimo, min(maximo, valor))


# LEITURA E ESCRITA DO HISTÓRICO

def carregar_historico():
    """Lê o arquivo JSON do histórico e devolve uma lista de partidas.
    Se o arquivo não existir ou estiver corrompido, devolve lista vazia,
    para que o jogo continue funcionando normalmente."""
    historico = []
    if not os.path.exists(ARQUIVO_HISTORICO):
        return historico
    try:
        with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
    except (OSError, json.JSONDecodeError) as erro:
        print(f"[AVISO] Não foi possível ler o histórico: {erro}")
        return historico
    if not isinstance(dados, list):
        return historico
    # percorre as entradas e aproveita só as válidas
    for entrada in dados:
        if len(historico) >= MAXIMO_HISTORICO:
            break            # BREAK: já atingimos o número máximo guardado
        if not isinstance(entrada, dict):
            continue         # CONTINUE: entrada corrompida, pula
        if "score" not in entrada or "ok" not in entrada:
            continue         # CONTINUE: faltam campos obrigatórios, pula
        historico.append(entrada)
    return historico


def salvar_historico(historico):
    """Grava a lista de partidas no arquivo JSON (sobrescreve o arquivo).
    Devolve True em caso de sucesso e False se não for possível gravar."""
    try:
        with open(ARQUIVO_HISTORICO, "w", encoding="utf-8") as arquivo:
            json.dump(historico[-MAXIMO_HISTORICO:], arquivo,
                      ensure_ascii=False, indent=2)
        return True
    except OSError as erro:
        print(f"[AVISO] Não foi possível salvar o histórico: {erro}")
        return False


# CLASSE DO FOGUETE (física e combustível)

class Foguete:
    """Representa o foguete do jogador: guarda os três estágios com
    seu combustível, a vida do casco, a posição e a velocidade atuais."""

    def __init__(self, alocacao, modificadores):
        """Cria um foguete novo a partir da alocação de pontos feita pelo
        jogador e dos bônus acumulados nas rodadas anteriores."""
        self.modificadores = modificadores
        self.alocacao = dict(alocacao)

        # fator de capacidade = alocação de combustível × bônus das cartas
        fator_combustivel = ((1 + 0.15 * alocacao["combustivel"])
                             * modificadores["capacidade_combustivel"])
        self.capacidade = [c * fator_combustivel for c in CAPACIDADE_COMBUSTIVEL]
        self.combustivel = list(self.capacidade)

        # multiplicador de empuxo = alocação de motor × bônus das cartas
        self.multiplicador_empuxo = ((1 + 0.10 * alocacao["motor"])
                                     * modificadores["empuxo"])

        # vida máxima do casco
        self.vida_maxima = (40 + 12 * alocacao["escudo"]
                            + modificadores["vida"])
        self.vida = self.vida_maxima

        self.carga = alocacao["carga"]

        # estado físico
        self.estagio = 0
        self.altitude = 0.0
        self.velocidade_vertical = 0.0
        self.velocidade_horizontal = 0.0
        self.posicao_x = LARGURA / 2
        self.queimando = 0.0    # fração do motor efetivamente em queima

    def massa(self):
        """Devolve a massa total atual (estrutura + combustível restante)."""
        massa_total = 10 + 3 * self.carga
        for i in range(self.estagio, 3):
            massa_total += (MASSA_SECA_ESTAGIO[i] * self.modificadores["massa_seca"]
                            + MASSA_COMBUSTIVEL * self.combustivel[i])
        return massa_total

    def empuxo(self):
        """Devolve o empuxo do estágio atual já com o multiplicador aplicado."""
        return EMPUXO_ESTAGIO[self.estagio] * self.multiplicador_empuxo

    def combustivel_total(self):
        """Soma o combustível restante em todos os estágios ainda acoplados."""
        return sum(self.combustivel[self.estagio:])

    def separar_estagio(self):
        """Descarta o estágio atual e passa para o próximo.
        Devolve True se conseguiu separar, False se já está no último."""
        if self.estagio < 2:
            self.estagio += 1
            return True
        return False

    def _queimar(self, taxa, dt):
        """Consome combustível do estágio atual a uma 'taxa' por segundo.
        Devolve a fração efetivamente queimada (0 se não havia combustível)."""
        necessario = taxa * dt
        if necessario <= 0 or self.combustivel[self.estagio] <= 0:
            return 0.0
        usado = min(necessario, self.combustivel[self.estagio])
        self.combustivel[self.estagio] -= usado
        return usado / necessario

    def _movimento_lateral(self, direcao, dt, modo_aceleracao):
        """Aplica movimento lateral, consumindo um pouco de combustível.
        No espaço (modo_aceleracao=True) muda a velocidade horizontal;
        na atmosfera apenas empurra a posição diretamente."""
        if direcao == 0 or self.combustivel[self.estagio] <= 0:
            return
        self._queimar(0.8 * self.modificadores["controle_lateral"], dt)
        if modo_aceleracao:
            self.velocidade_horizontal += direcao * 90 * dt
        else:
            self.posicao_x += direcao * 170 * dt

    def atualizar_voo(self, dt, acelerar, frear, direcao, vento=0.0, em_nuvem=False):
        """Executa um passo da física de voo: gravidade, empuxo, arrasto,
        vento lateral e turbulência dentro das nuvens."""
        # gravidade cai com a altitude mas nunca abaixo de 20% de G0
        gravidade = GRAVIDADE_TERRA * max(0.20, 1 - self.altitude / 2500)
        na_atmosfera = self.altitude < ALTITUDE_ATMOSFERA
        densidade_ar = limitar(1 - self.altitude / ALTITUDE_ATMOSFERA, 0, 1)

        aceleracao = -gravidade
        self.queimando = 0.0

        # motor principal
        if acelerar:
            taxa = (CONSUMO_BASE * self.modificadores["consumo"]
                    * (1.0 if na_atmosfera else 0.5))
            fracao = self._queimar(taxa, dt)
            aceleracao += self.empuxo() / self.massa() * fracao
            self.queimando = fracao

        # freio (só funciona no espaço)
        elif frear and not na_atmosfera:
            taxa = CONSUMO_BASE * self.modificadores["consumo"] * 0.25
            fracao = self._queimar(taxa, dt)
            aceleracao -= 0.5 * self.empuxo() / self.massa() * fracao

        # arrasto aerodinâmico (opõe-se à velocidade vertical, só na atmosfera)
        if na_atmosfera and densidade_ar > 0.02 and abs(self.velocidade_vertical) > 1:
            aceleracao_arrasto = (COEFICIENTE_ARRASTO
                                  * (self.velocidade_vertical ** 2)
                                  * densidade_ar)
            if self.velocidade_vertical > 0:
                aceleracao -= aceleracao_arrasto
            else:
                aceleracao += aceleracao_arrasto

        # arrasto espacial: freia a subida, exige mais empuxo (força usar os 3 estágios)
        if not na_atmosfera and self.velocidade_vertical > 0:
            aceleracao -= ARRASTO_ESPACO * self.velocidade_vertical

        # turbulência dentro das nuvens
        if em_nuvem:
            aceleracao += random.uniform(-INTENSIDADE_TURBULENCIA,
                                         INTENSIDADE_TURBULENCIA)

        self._movimento_lateral(direcao, dt, False)

        # vento empurra o foguete de lado na atmosfera
        if na_atmosfera:
            self.posicao_x += vento * densidade_ar * dt

        self.posicao_x = limitar(self.posicao_x, 40, LARGURA - 40)
        self.velocidade_vertical += aceleracao * dt
        self.altitude += self.velocidade_vertical * dt

    def atualizar_pouso(self, dt, acelerar, direcao):
        """Executa um passo da física durante a tela de pouso (gravidade lunar)."""
        aceleracao = -GRAVIDADE_LUA
        self.queimando = 0.0
        if acelerar:
            fracao = self._queimar(3.0 * self.modificadores["consumo"], dt)
            aceleracao += 0.55 * self.empuxo() / self.massa() * fracao
            self.queimando = fracao
        self._movimento_lateral(direcao, dt, True)
        self.velocidade_vertical += aceleracao * dt
        self.altitude += self.velocidade_vertical * dt
        self.posicao_x += self.velocidade_horizontal * dt
        self.posicao_x = limitar(self.posicao_x, 30, LARGURA - 30)


# DESENHO DO FOGUETE

def desenhar_foguete(superficie, posicao_x, centro_y, estagio, queimando):
    """Desenha o foguete na 'superficie' alvo.
    'centro_y' é a linha de referência vertical; 'estagio' define quais
    módulos ainda estão acoplados; 'queimando' desenha a chama do motor."""
    cores = [(205, 205, 215), (225, 175, 90), (215, 95, 95)]
    alturas = [44, 34, 26]
    larguras = [26, 22, 18]
    altura_total = sum(alturas[estagio:]) + 16
    y = centro_y + altura_total / 2

    # chama do motor
    if queimando > 0:
        tamanho_chama = random.randint(18, 34) * (0.4 + queimando)
        pygame.draw.polygon(superficie, (255, 170, 40),
                            [(posicao_x - 9, y), (posicao_x + 9, y),
                             (posicao_x, y + tamanho_chama)])
        pygame.draw.polygon(superficie, (255, 240, 120),
                            [(posicao_x - 4, y), (posicao_x + 4, y),
                             (posicao_x, y + tamanho_chama * 0.6)])

    # módulos de cada estágio (de baixo para cima)
    for i in range(estagio, 3):
        pygame.draw.rect(superficie, cores[i],
                         (posicao_x - larguras[i] / 2, y - alturas[i],
                          larguras[i], alturas[i]),
                         border_radius=3)
        pygame.draw.line(superficie, (60, 60, 70),
                         (posicao_x - larguras[i] / 2, y - alturas[i]),
                         (posicao_x + larguras[i] / 2, y - alturas[i]), 2)
        y -= alturas[i]

    # cone (nariz)
    pygame.draw.polygon(superficie, (230, 60, 60),
                        [(posicao_x - 9, y), (posicao_x + 9, y),
                         (posicao_x, y - 16)])

    # aletas do estágio atual
    y_base = centro_y + altura_total / 2
    pygame.draw.polygon(superficie, (170, 50, 50),
                        [(posicao_x - larguras[estagio] / 2, y_base),
                         (posicao_x - larguras[estagio] / 2 - 9, y_base + 6),
                         (posicao_x - larguras[estagio] / 2, y_base - 16)])
    pygame.draw.polygon(superficie, (170, 50, 50),
                        [(posicao_x + larguras[estagio] / 2, y_base),
                         (posicao_x + larguras[estagio] / 2 + 9, y_base + 6),
                         (posicao_x + larguras[estagio] / 2, y_base - 16)])


# CLASSE PRINCIPAL DO JOGO

class Jogo:
    """Classe principal: gerencia estados, telas, entradas e o histórico."""

    def __init__(self):
        """Inicializa o Pygame, fontes, estrelas, cache de nuvens e carrega
        o histórico de partidas do disco."""
        pygame.init()
        pygame.display.set_caption("Missão Lua")
        self.tela = pygame.display.set_mode((LARGURA, ALTURA))
        self.relogio = pygame.time.Clock()

        # fontes reutilizadas em todas as telas
        self.fonte_pequena = pygame.font.SysFont("arial", 18)
        self.fonte_media = pygame.font.SysFont("arial", 26, bold=True)
        self.fonte_grande = pygame.font.SysFont("arial", 56, bold=True)
        self.fonte_gigante = pygame.font.SysFont("arial", 140, bold=True)

        # campo de estrelas: (x, y, brilho)
        self.estrelas = [[random.randint(0, LARGURA), random.randint(0, ALTURA),
                          random.uniform(0.2, 1)] for _ in range(120)]

        self.estado = "menu"
        self.estado_anterior = "menu"
        self.modificadores = novos_modificadores()
        self.rodada = 1
        self.pontuacao_total = 0
        self.selecao = 0
        self.tempo_contagem = 0.0
        self.valor_vento = 0.0
        self.tempo_meteoro = 0.0

        # pré-renderiza as nuvens em superfícies transparentes
        self._cache_nuvens = {}
        for _, espessura, _ in CAMADAS_NUVENS:
            if espessura in self._cache_nuvens:
                continue
            superficie = pygame.Surface((espessura * 3, espessura), pygame.SRCALPHA)
            pygame.draw.ellipse(superficie, (255, 255, 255, 180),
                                (0, espessura // 3,
                                 espessura * 2, espessura * 2 // 3))
            pygame.draw.ellipse(superficie, (255, 255, 255, 200),
                                (espessura // 2, 0,
                                 espessura * 3 // 2, espessura * 3 // 4))
            pygame.draw.ellipse(superficie, (255, 255, 255, 190),
                                (espessura, espessura // 4,
                                 espessura * 2, espessura // 2))
            self._cache_nuvens[espessura] = superficie

        # carrega o histórico e calcula o recorde inicial
        self.historico = carregar_historico()
        self.recorde = self._calcular_recorde()
        self.recorde_anterior = self.recorde
        self.novo_recorde = False

    # ---- utilitários de texto / estrelas ----

    def escrever_texto(self, texto, fonte, cor, posicao, centralizado=False):
        """Desenha um texto na tela. Se 'centralizado' for True, 'posicao'
        representa o centro do texto; caso contrário, o canto superior esquerdo."""
        imagem = fonte.render(texto, True, cor)
        retangulo = imagem.get_rect()
        if centralizado:
            retangulo.center = posicao
        else:
            retangulo.topleft = posicao
        self.tela.blit(imagem, retangulo)

    def desenhar_estrelas(self, deslocamento=0.0, brilho=255):
        """Desenha o campo de estrelas com rolagem vertical.
        'deslocamento' define a velocidade aparente e 'brilho' a intensidade."""
        for estrela in self.estrelas:
            estrela[1] = (estrela[1] + deslocamento * estrela[2]) % ALTURA
            cor = int(brilho * estrela[2])
            self.tela.fill((cor, cor, cor), (estrela[0], estrela[1], 2, 2))

    # ---- histórico ----

    def _calcular_recorde(self):
        """Percorre o histórico e devolve a maior pontuação já registrada."""
        recorde = 0
        for entrada in self.historico:
            pontos = entrada.get("score", 0)
            if pontos > recorde:
                recorde = pontos
        return recorde

    def registrar_resultado(self, sucesso, motivo):
        """Adiciona a partida ao histórico, grava no arquivo e atualiza o recorde."""
        pontos = self.resultado["pontos"]
        entrada = {
            "rnd": self.rodada,
            "score": pontos,
            "total": self.pontuacao_total,
            "ok": bool(sucesso),
            "reason": motivo,
            "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        }
        self.historico.append(entrada)
        salvar_historico(self.historico)

        self.recorde_anterior = self.recorde
        self.novo_recorde = pontos > self.recorde and self.recorde > 0
        if pontos > self.recorde:
            self.recorde = pontos

    # ---- atmosfera ----

    def vento_em(self, altitude):
        """Calcula o vento lateral em uma altitude. Combina uma componente
        senoidal suave com uma rajada mais rápida. No espaço, devolve 0."""
        if altitude >= ALTITUDE_ATMOSFERA:
            return 0.0
        tempo = pygame.time.get_ticks() / 1000.0
        densidade_ar = limitar(1 - altitude / ALTITUDE_ATMOSFERA, 0, 1)
        base = math.sin(altitude * 0.008 + tempo * 0.5) * FORCA_VENTO * densidade_ar
        rajada = math.sin(altitude * 0.03 + tempo * 2.1) * 30 * densidade_ar
        return base + rajada

    def dentro_da_nuvem(self, altitude):
        """Retorna True se a altitude estiver dentro de alguma camada de nuvem."""
        for altitude_nuvem, espessura, _ in CAMADAS_NUVENS:
            if (altitude_nuvem - espessura / 2
                    < altitude
                    < altitude_nuvem + espessura / 2):
                return True
        return False

    # ---- transições de estado ----

    def nova_rodada(self):
        """Sorteia 3 cartas e entra na tela de escolha de carta."""
        self.cartas_disponiveis = random.sample(CARTAS, 3)
        self.selecao = 1
        self.estado = "cartas"

    def escolher_carta(self, indice):
        """Aplica o efeito da carta escolhida e vai para a alocação de pontos."""
        nome, descricao, chave, valor, modo = self.cartas_disponiveis[indice]
        if modo == "add":
            self.modificadores[chave] += valor
        else:
            self.modificadores[chave] *= valor
        self.alocacao = {c: 0 for c in CATEGORIAS}
        self.selecao = 0
        self.estado = "alocacao"

    def pontos_restantes(self):
        """Devolve quantos pontos de melhoria ainda podem ser distribuídos."""
        return 20 + self.modificadores["pontos"] - sum(self.alocacao.values())

    def iniciar_contagem(self):
        """Cria o foguete com a alocação atual e entra na contagem regressiva."""
        self.foguete = Foguete(self.alocacao, self.modificadores)
        self.tempo_contagem = 3.99
        self.estado = "contagem"

    def iniciar_voo(self):
        """Zera os controles do voo e muda para o estado de voo."""
        self.obstaculos = []
        self.detritos = []
        self.distancia_acumulada = 0.0
        self.tempo_alien = 4.0
        self.invencibilidade = 0.0
        self.altitude_maxima = 0.0
        self.piscar_dano = 0.0
        self.tempo_voo = 0.0
        self.pressao_maxima = 0.0
        self.valor_vento = 0.0
        self.tempo_meteoro = 1.0
        self.estado = "voo"

    def iniciar_pouso(self):
        """Prepara a cena de pouso: sorteia a plataforma e posiciona o foguete."""
        foguete = self.foguete
        foguete.altitude = 520.0
        foguete.velocidade_vertical = -limitar(foguete.velocidade_vertical, 15, 100)
        foguete.velocidade_horizontal = 0.0
        foguete.posicao_x = random.randint(300, 660)
        self.plataforma_x = random.choice([random.randint(150, 300),
                                           random.randint(660, 810)])
        self.plataforma_largura = 130
        self.estado = "pouso"

    def finalizar_missao(self, sucesso, motivo):
        """Calcula a pontuação da rodada, registra no histórico e mostra o resultado."""
        foguete = self.foguete
        linhas = []
        if sucesso:
            combustivel_restante = sum(foguete.combustivel)
            na_plataforma = (abs(foguete.posicao_x - self.plataforma_x)
                             <= self.plataforma_largura / 2)
            linhas.append(("Pouso concluído", 1000))
            linhas.append((f"Combustível restante ({combustivel_restante:.0f})",
                           int(combustivel_restante * 5)))
            linhas.append((f"Casco íntegro ({foguete.vida:.0f}/{foguete.vida_maxima:.0f})",
                           int(foguete.vida * 5)))
            linhas.append((f"Carga entregue (x{foguete.carga})",
                           int(foguete.carga * 150 * self.modificadores["valor_carga"])))
            if na_plataforma:
                linhas.append(("Pouso na plataforma", 300))
            if abs(foguete.velocidade_vertical) < 8:
                linhas.append(("Pouso suave", 200))
        else:
            progresso = int(300 * limitar(self.altitude_maxima / ALTITUDE_LUA, 0, 1))
            linhas.append(("Progresso até a Lua", progresso))
        pontos = sum(v for _, v in linhas)
        self.pontuacao_total += pontos
        self.resultado = {"sucesso": sucesso, "motivo": motivo,
                          "linhas": linhas, "pontos": pontos}
        self.registrar_resultado(sucesso, motivo)
        self.estado = "resultado"

    # ---- entrada do usuário ----

    def ao_pressionar_tecla(self, tecla):
        """Trata o pressionamento de uma tecla no estado atual."""
        # ESC: dentro do histórico volta; fora dele encerra o jogo
        if tecla == pygame.K_ESCAPE:
            if self.estado == "historico":
                self.estado = self.estado_anterior
                return
            pygame.quit()
            sys.exit()

        estado_atual = self.estado
        if estado_atual == "menu":
            if tecla in (pygame.K_RETURN, pygame.K_SPACE):
                self.nova_rodada()
            elif tecla == pygame.K_h:
                self.estado_anterior = "menu"
                self.estado = "historico"

        elif estado_atual == "cartas":
            if tecla in (pygame.K_LEFT, pygame.K_a):
                self.selecao = (self.selecao - 1) % 3
            elif tecla in (pygame.K_RIGHT, pygame.K_d):
                self.selecao = (self.selecao + 1) % 3
            elif tecla in (pygame.K_1, pygame.K_2, pygame.K_3):
                self.escolher_carta(tecla - pygame.K_1)
            elif tecla == pygame.K_RETURN:
                self.escolher_carta(self.selecao)

        elif estado_atual == "alocacao":
            if tecla in (pygame.K_UP, pygame.K_w):
                self.selecao = (self.selecao - 1) % 4
            elif tecla in (pygame.K_DOWN, pygame.K_s):
                self.selecao = (self.selecao + 1) % 4
            elif (tecla in (pygame.K_RIGHT, pygame.K_d)
                  and self.pontos_restantes() > 0):
                self.alocacao[CATEGORIAS[self.selecao]] += 1
            elif (tecla in (pygame.K_LEFT, pygame.K_a)
                  and self.alocacao[CATEGORIAS[self.selecao]] > 0):
                self.alocacao[CATEGORIAS[self.selecao]] -= 1
            elif (tecla == pygame.K_RETURN
                  and self.pontos_restantes() == 0):
                self.iniciar_contagem()

        elif estado_atual in ("voo", "pouso") and tecla == pygame.K_SPACE:
            foguete = self.foguete
            estagio_antigo = foguete.estagio
            if foguete.separar_estagio() and estado_atual == "voo":
                self.detritos.append({
                    "posicao_x": foguete.posicao_x,
                    "altitude": foguete.altitude,
                    "velocidade_vertical": foguete.velocidade_vertical - 8,
                    "velocidade_x": random.choice([-40, 40]),
                    "estagio": estagio_antigo,
                })

        elif estado_atual == "resultado":
            if tecla == pygame.K_RETURN:
                self.rodada += 1
                self.nova_rodada()
            elif tecla == pygame.K_h:
                self.estado_anterior = "resultado"
                self.estado = "historico"

    def ao_clicar(self, posicao):
        """Trata cliques do mouse nas telas que aceitam clique."""
        if self.estado == "cartas":
            for i in range(3):
                if self.retangulo_carta(i).collidepoint(posicao):
                    self.escolher_carta(i)
        elif self.estado == "menu":
            self.nova_rodada()

    def retangulo_carta(self, indice):
        """Devolve o retângulo de tela ocupado pela carta 'indice'."""
        return pygame.Rect(45 + indice * 300, 200, 270, 340)

    # ---- atualização (lógica) ----

    def atualizar(self, dt):
        """Atualiza o estado lógico do jogo de acordo com o estado atual."""
        if self.estado == "contagem":
            self.tempo_contagem -= dt
            if self.tempo_contagem <= 0:
                self.iniciar_voo()
        elif self.estado == "voo":
            self.atualizar_voo(dt)
        elif self.estado == "pouso":
            self.atualizar_pouso(dt)

    def ler_teclas(self):
        """Lê o estado atual do teclado e devolve (acelerar, frear, direcao)."""
        teclas = pygame.key.get_pressed()
        acelerar = teclas[pygame.K_UP] or teclas[pygame.K_w]
        frear = teclas[pygame.K_DOWN] or teclas[pygame.K_s]
        direcao = ((teclas[pygame.K_RIGHT] or teclas[pygame.K_d])
                   - (teclas[pygame.K_LEFT] or teclas[pygame.K_a]))
        return acelerar, frear, direcao

    def atualizar_voo(self, dt):
        """Executa um passo do voo: física, colisões, spawn de obstáculos
        e verificação de condições de fim de missão."""
        foguete = self.foguete
        acelerar, frear, direcao = self.ler_teclas()
        vento = self.vento_em(foguete.altitude)
        em_nuvem = self.dentro_da_nuvem(foguete.altitude)
        self.valor_vento = vento

        foguete.atualizar_voo(dt, acelerar, frear, direcao, vento, em_nuvem)
        self.tempo_voo += dt
        self.altitude_maxima = max(self.altitude_maxima, foguete.altitude)
        self.invencibilidade = max(0, self.invencibilidade - dt)
        self.piscar_dano = max(0, self.piscar_dano - dt)

        # Max Q: pressão dinâmica danifica o casco em ar denso
        if (foguete.altitude < ALTITUDE_ATMOSFERA
                and abs(foguete.velocidade_vertical) > 5):
            densidade_ar = limitar(1 - foguete.altitude / ALTITUDE_ATMOSFERA, 0, 1)
            pressao = 0.5 * densidade_ar * (foguete.velocidade_vertical ** 2)
            self.pressao_maxima = max(self.pressao_maxima, pressao)
            if pressao > LIMITE_DANO_PRESSAO:
                foguete.vida -= (pressao - LIMITE_DANO_PRESSAO) * 0.002 * dt
                self.piscar_dano = max(self.piscar_dano, 0.1)

        # colisão com o chão (pouso forçado perto do início)
        if foguete.altitude <= 0:
            if foguete.velocidade_vertical < -15:
                return self.finalizar_missao(False, "O foguete caiu de volta na Terra.")
            foguete.altitude = 0.0
            foguete.velocidade_vertical = max(foguete.velocidade_vertical, 0)

        # atualiza detritos (estágios descartados)
        for detrito in self.detritos:
            detrito["velocidade_vertical"] -= (GRAVIDADE_TERRA
                                               * max(0.20, 1 - detrito["altitude"] / 2500)
                                               * dt)
            detrito["altitude"] += detrito["velocidade_vertical"] * dt
            detrito["posicao_x"] += detrito["velocidade_x"] * dt
        self.detritos = [d for d in self.detritos
                         if Y_FOGUETE - (d["altitude"] - foguete.altitude) < ALTURA + 80
                         and d["altitude"] > 0]

        # === ESPAÇO: asteroides por distância e aliens por tempo ===
        if ALTITUDE_ATMOSFERA < foguete.altitude < ALTITUDE_LUA - 2000:
            self.distancia_acumulada += max(foguete.velocidade_vertical, 0) * dt
            while self.distancia_acumulada >= 150:
                self.distancia_acumulada -= 150
                self.obstaculos.append({
                    "tipo": "asteroide",
                    "posicao_x": random.randint(40, LARGURA - 40),
                    "altitude": foguete.altitude + Y_FOGUETE + 60,
                    "raio": random.randint(14, 32),
                    "velocidade_x": random.uniform(-25, 25),
                })
            if foguete.altitude > ALTITUDE_ATMOSFERA + 400:
                self.tempo_alien -= dt
                if self.tempo_alien <= 0:
                    self.tempo_alien = random.uniform(4, 7)
                    self.obstaculos.append({
                        "tipo": "alien",
                        "posicao_x": random.randint(60, LARGURA - 60),
                        "altitude": foguete.altitude + Y_FOGUETE + 60,
                        "raio": 20,
                        "velocidade_x": 0,
                    })

        # === APROXIMAÇÃO: campo de meteoros ===
        elif ALTITUDE_LUA - 2000 <= foguete.altitude < ALTITUDE_LUA:
            self.tempo_meteoro -= dt
            if self.tempo_meteoro <= 0:
                self.tempo_meteoro = random.uniform(0.2, 0.6)
                self.obstaculos.append({
                    "tipo": "meteoro",
                    "posicao_x": random.randint(40, LARGURA - 40),
                    "altitude": foguete.altitude + Y_FOGUETE + 60,
                    "raio": random.randint(8, 18),
                    "velocidade_x": random.uniform(-80, 80),
                })

        # atualiza obstáculos e verifica colisões
        for obstaculo in self.obstaculos:
            if obstaculo["tipo"] == "alien":
                obstaculo["posicao_x"] += (limitar(foguete.posicao_x
                                                   - obstaculo["posicao_x"],
                                                   -1, 1)
                                           * 75 * dt)
            else:
                obstaculo["posicao_x"] += obstaculo["velocidade_x"] * dt
            tela_y = Y_FOGUETE - (obstaculo["altitude"] - foguete.altitude)
            if tela_y > ALTURA + 60:
                obstaculo["morto"] = True
            elif (self.invencibilidade <= 0
                  and math.hypot(obstaculo["posicao_x"] - foguete.posicao_x,
                                 tela_y - Y_FOGUETE) < obstaculo["raio"] + 14):
                obstaculo["morto"] = True
                self.invencibilidade = 0.6
                self.piscar_dano = 0.25
                if obstaculo["tipo"] == "asteroide":
                    foguete.vida -= 20
                elif obstaculo["tipo"] == "meteoro":
                    foguete.vida -= 15
                else:
                    foguete.vida -= 12
                    foguete.combustivel[foguete.estagio] = max(
                        0, foguete.combustivel[foguete.estagio] - 12)
        self.obstaculos = [o for o in self.obstaculos if not o.get("morto")]

        # condições de fim
        if foguete.vida <= 0:
            return self.finalizar_missao(False, "O casco foi destruído.")
        if foguete.altitude >= ALTITUDE_LUA:
            return self.iniciar_pouso()
        if (foguete.altitude > 5
                and foguete.velocidade_vertical < 0
                and foguete.combustivel_total() <= 0
                and foguete.altitude < 50):
            return self.finalizar_missao(False, "Sem combustível: o foguete despencou.")

    def atualizar_pouso(self, dt):
        """Executa um passo da simulação durante o pouso lunar e verifica
        se o foguete pousou dentro dos limites seguros."""
        foguete = self.foguete
        acelerar, _, direcao = self.ler_teclas()
        foguete.atualizar_pouso(dt, acelerar, direcao)
        if foguete.altitude <= 0:
            foguete.altitude = 0
            if (abs(foguete.velocidade_vertical) <= 22
                    and abs(foguete.velocidade_horizontal) <= 30):
                self.finalizar_missao(True, "Pouso bem-sucedido!")
            else:
                self.finalizar_missao(
                    False,
                    f"Colisão com a Lua a {abs(foguete.velocidade_vertical):.0f} m/s.")

    # ---- desenho ----

    def desenhar(self):
        """Chama o desenho apropriado para o estado atual e atualiza a tela."""
        self.tela.fill((8, 8, 20))
        if self.estado == "menu":
            self.desenhar_menu()
        elif self.estado == "cartas":
            self.desenhar_cartas()
        elif self.estado == "alocacao":
            self.desenhar_alocacao()
        elif self.estado == "contagem":
            self.desenhar_contagem()
        elif self.estado == "voo":
            self.desenhar_voo()
        elif self.estado == "pouso":
            self.desenhar_pouso()
        elif self.estado == "resultado":
            self.desenhar_resultado()
        elif self.estado == "historico":
            self.desenhar_historico()
        pygame.display.flip()

    def desenhar_voo(self):
        """Desenha toda a cena de voo: céu em gradiente, sol, estrelas, Lua,
        chão, nuvens, obstáculos, foguete, HUD e efeitos."""
        tela = self.tela
        foguete = self.foguete

        # ----- céu em gradiente (20 faixas horizontais) -----
        for i in range(20):
            posicao_faixa = i / 19
            altitude_faixa = foguete.altitude + (1 - posicao_faixa) * 200
            fator_atmosfera = limitar(altitude_faixa / ALTITUDE_ATMOSFERA, 0, 1)
            # cor na altitude da faixa
            vermelho_base = int(120 * (1 - fator_atmosfera) + 8 * fator_atmosfera)
            verde_base = int(180 * (1 - fator_atmosfera) + 8 * fator_atmosfera)
            azul_base = int(230 * (1 - fator_atmosfera) + 20 * fator_atmosfera)
            # cor 400m acima (dá a sensação de gradiente)
            fator_topo = limitar((altitude_faixa + 400) / ALTITUDE_ATMOSFERA, 0, 1)
            vermelho_topo = int(40 * (1 - fator_topo) + 4 * fator_topo)
            verde_topo = int(90 * (1 - fator_topo) + 4 * fator_topo)
            azul_topo = int(180 * (1 - fator_topo) + 12 * fator_topo)
            # interpola topo → base conforme a posição da faixa
            vermelho = int(vermelho_topo + (vermelho_base - vermelho_topo) * posicao_faixa)
            verde = int(verde_topo + (verde_base - verde_topo) * posicao_faixa)
            azul = int(azul_topo + (azul_base - azul_topo) * posicao_faixa)
            pygame.draw.rect(tela, (vermelho, verde, azul),
                             (0, i * ALTURA // 20, LARGURA, ALTURA // 20 + 1))

        # ----- sol (some conforme a altitude) -----
        fator_altitude = limitar(foguete.altitude / ALTITUDE_ATMOSFERA, 0, 1)
        transparencia_sol = limitar(1 - fator_altitude * 1.3, 0, 1)
        if transparencia_sol > 0.02:
            sol_x, sol_y = 820, 130
            for raio, alfa in [(90, 40), (60, 80), (38, 150), (22, 255)]:
                superficie = pygame.Surface((raio * 2, raio * 2), pygame.SRCALPHA)
                cor = (255, 240, 180, int(alfa * transparencia_sol))
                pygame.draw.circle(superficie, cor, (raio, raio), raio)
                tela.blit(superficie, (sol_x - raio, sol_y - raio))

        # ----- estrelas -----
        if foguete.altitude > 150:
            self.desenhar_estrelas(
                foguete.velocidade_vertical * 0.016,
                int(255 * limitar((foguete.altitude - 150) / 650, 0, 1)))

        # ----- Lua: cresce conforme a aproximação -----
        if foguete.altitude > ALTITUDE_ATMOSFERA * 0.6:
            distancia_lua = max(1, ALTITUDE_LUA - foguete.altitude)
            progresso = limitar(
                1 - distancia_lua / (ALTITUDE_LUA - ALTITUDE_ATMOSFERA * 0.6),
                0, 1)
            raio_lua = int(12 + 155 * progresso ** 1.8)
            lua_y = 130
            pygame.draw.circle(tela, (200, 200, 210),
                               (LARGURA // 2, lua_y), raio_lua)
            if raio_lua > 25:
                pygame.draw.circle(tela, (170, 170, 180),
                                   (LARGURA // 2 - raio_lua // 3,
                                    lua_y - raio_lua // 4),
                                   max(3, raio_lua // 5))
                pygame.draw.circle(tela, (170, 170, 180),
                                   (LARGURA // 2 + raio_lua // 4,
                                    lua_y + raio_lua // 5),
                                   max(2, raio_lua // 6))
                pygame.draw.circle(tela, (170, 170, 180),
                                   (LARGURA // 2 + raio_lua // 5,
                                    lua_y - raio_lua // 3),
                                   max(2, raio_lua // 7))

        # ----- chão, montanhas e plataforma -----
        chao_y = Y_FOGUETE + foguete.altitude + 35
        if chao_y < ALTURA:
            pygame.draw.rect(tela, (60, 130, 60),
                             (0, chao_y, LARGURA, ALTURA - chao_y))
            for i in range(10):
                montanha_x = ((i * 140 - int(foguete.posicao_x * 0.2))
                              % (LARGURA + 200) - 100)
                montanha_altura = 40 + (i * 37) % 55
                pygame.draw.polygon(tela, (50, 105, 50),
                                    [(montanha_x, chao_y),
                                     (montanha_x + 70, chao_y - montanha_altura),
                                     (montanha_x + 140, chao_y)])
            if chao_y < ALTURA - 20:
                plataforma_x = LARGURA // 2
                pygame.draw.rect(tela, (120, 120, 130),
                                 (plataforma_x - 55, chao_y - 6, 110, 6))
                pygame.draw.rect(tela, (150, 90, 60),
                                 (plataforma_x + 55, chao_y - 90, 10, 84))
                pygame.draw.rect(tela, (150, 90, 60),
                                 (plataforma_x + 55, chao_y - 90, 30, 5))
                pygame.draw.rect(tela, (150, 90, 60),
                                 (plataforma_x + 55, chao_y - 55, 30, 5))

        # ----- nuvens -----
        for altitude_nuvem, espessura, quantidade in CAMADAS_NUVENS:
            nuvem = self._cache_nuvens[espessura]
            for i in range(quantidade):
                nuvem_x = (i * 233 + altitude_nuvem * 17) % LARGURA
                nuvem_y = Y_FOGUETE - (altitude_nuvem - foguete.altitude)
                if -120 < nuvem_y < ALTURA + 120:
                    tela.blit(nuvem, (nuvem_x - espessura, nuvem_y))

        # ----- obstáculos -----
        for obstaculo in self.obstaculos:
            tela_y = Y_FOGUETE - (obstaculo["altitude"] - foguete.altitude)
            if obstaculo["tipo"] == "asteroide":
                pygame.draw.circle(tela, (120, 105, 95),
                                   (int(obstaculo["posicao_x"]), int(tela_y)),
                                   obstaculo["raio"])
                pygame.draw.circle(tela, (90, 78, 70),
                                   (int(obstaculo["posicao_x"]) - obstaculo["raio"] // 3,
                                    int(tela_y) - obstaculo["raio"] // 3),
                                   obstaculo["raio"] // 3)
            elif obstaculo["tipo"] == "meteoro":
                pygame.draw.circle(tela, (255, 150, 50),
                                   (int(obstaculo["posicao_x"]), int(tela_y)),
                                   obstaculo["raio"])
                pygame.draw.circle(tela, (255, 220, 100),
                                   (int(obstaculo["posicao_x"]), int(tela_y)),
                                   max(2, obstaculo["raio"] // 2))
                for j in range(3):
                    tamanho_rastro = int(obstaculo["raio"] * (1 - j / 4))
                    if tamanho_rastro > 1:
                        pygame.draw.circle(tela, (200, 80, 20),
                                           (int(obstaculo["posicao_x"]),
                                            int(tela_y + obstaculo["raio"] + j * 8)),
                                           tamanho_rastro)
            else:  # alien
                pygame.draw.ellipse(tela, (110, 220, 130),
                                    (obstaculo["posicao_x"] - 24,
                                     tela_y - 10, 48, 20))
                pygame.draw.ellipse(tela, (180, 255, 200),
                                    (obstaculo["posicao_x"] - 12,
                                     tela_y - 18, 24, 16))

        # ----- detritos -----
        for detrito in self.detritos:
            tela_y = Y_FOGUETE - (detrito["altitude"] - foguete.altitude)
            pygame.draw.rect(tela, (150, 150, 160),
                             (detrito["posicao_x"] - 12, tela_y - 20, 24, 40),
                             border_radius=3)

        # ----- linhas de velocidade (só na atmosfera) -----
        velocidade = abs(foguete.velocidade_vertical)
        if velocidade > 60:
            esmaecer = limitar(1 - foguete.altitude / ALTITUDE_ATMOSFERA, 0, 1)
            if esmaecer > 0.02:
                intensidade = limitar((velocidade - 60) / 200, 0, 1) * esmaecer
                quantidade = int(22 * intensidade)
                semente = int(pygame.time.get_ticks() / 40)
                cor = (200, 220, 240)
                for i in range(quantidade):
                    linha_x = (i * 47 + semente) % LARGURA
                    linha_y = (i * 113 + semente * 3) % ALTURA
                    comprimento = int(30 + 70 * intensidade)
                    pygame.draw.line(tela, cor, (linha_x, linha_y),
                                     (linha_x, linha_y + comprimento), 1)

        # ----- fumaça do motor -----
        if foguete.queimando > 0.1:
            for i in range(3):
                y = Y_FOGUETE + 28 + i * 18
                tamanho = 10 - i * 2
                superficie = pygame.Surface((tamanho * 2, tamanho * 2),
                                            pygame.SRCALPHA)
                pygame.draw.circle(superficie,
                                   (220, 220, 230, int(150 * (1 - i / 3))),
                                   (tamanho, tamanho), tamanho)
                tela.blit(superficie,
                          (int(foguete.posicao_x - tamanho),
                           int(y - tamanho)))

        # ----- flash de dano -----
        if self.piscar_dano > 0:
            sobreposicao = pygame.Surface((LARGURA, ALTURA), pygame.SRCALPHA)
            sobreposicao.fill((255, 0, 0, int(120 * self.piscar_dano / 0.25)))
            tela.blit(sobreposicao, (0, 0))

        # ----- foguete -----
        if self.invencibilidade <= 0 or int(self.invencibilidade * 20) % 2 == 0:
            desenhar_foguete(tela, foguete.posicao_x, Y_FOGUETE,
                             foguete.estagio, foguete.queimando)

        self.desenhar_hud()

    def desenhar_barra(self, x, y, largura, altura, fracao, cor, rotulo=""):
        """Desenha uma barra de progresso simples (usada no HUD)."""
        pygame.draw.rect(self.tela, (30, 30, 40), (x, y, largura, altura))
        pygame.draw.rect(self.tela, cor,
                         (x, y, largura * limitar(fracao, 0, 1), altura))
        pygame.draw.rect(self.tela, (230, 230, 230), (x, y, largura, altura), 1)
        if rotulo:
            self.escrever_texto(rotulo, self.fonte_pequena, (255, 255, 255),
                                (x + largura + 8, y - 3))

    def desenhar_hud(self):
        """Desenha o HUD: barras de combustível, casco, altitude, velocidade,
        vento, aviso MAX Q e mensagens contextuais."""
        foguete = self.foguete

        # barras dos estágios
        for i in range(3):
            y = 16 + i * 24
            if i < foguete.estagio:
                self.escrever_texto(f"E{i + 1} descartado", self.fonte_pequena,
                                    (130, 130, 130), (16, y - 3))
                continue
            cor = ((255, 200, 60) if i == foguete.estagio
                   else (110, 160, 230))
            self.desenhar_barra(
                16, y, 170, 14,
                foguete.combustivel[i] / foguete.capacidade[i], cor,
                f"E{i + 1}{' ◀' if i == foguete.estagio else ''}")

        # barra do casco
        self.desenhar_barra(16, 96, 170, 14,
                            foguete.vida / foguete.vida_maxima,
                            (230, 80, 80), "Casco")

        # fase atual
        if foguete.altitude < ALTITUDE_ATMOSFERA:
            fase = "ATMOSFERA"
        elif foguete.altitude < ALTITUDE_LUA - 2000:
            fase = "ESPAÇO"
        else:
            fase = "APROXIMAÇÃO DA LUA"
        self.escrever_texto(fase, self.fonte_media, (255, 255, 255),
                            (LARGURA - 16 - self.fonte_media.size(fase)[0], 14))
        self.escrever_texto(f"Altitude: {foguete.altitude:6.0f}",
                            self.fonte_pequena, (255, 255, 255),
                            (LARGURA - 170, 50))
        self.escrever_texto(f"Velocidade: {foguete.velocidade_vertical:5.0f}",
                            self.fonte_pequena, (255, 255, 255),
                            (LARGURA - 170, 72))
        self.escrever_texto(
            f"Distância à Lua: {max(0, ALTITUDE_LUA - foguete.altitude):.0f}",
            self.fonte_pequena, (255, 255, 255), (LARGURA - 205, 94))

        # indicador de vento
        if foguete.altitude < ALTITUDE_ATMOSFERA and abs(self.valor_vento) > 5:
            direcao_vento = "→" if self.valor_vento > 0 else "←"
            forca = int(abs(self.valor_vento))
            cor = (255, 200, 100) if forca < 100 else (255, 140, 80)
            self.escrever_texto(f"VENTO {direcao_vento} {forca}",
                                self.fonte_media, cor, (LARGURA // 2, 30), True)

        # aviso de Max Q
        if foguete.altitude < ALTITUDE_ATMOSFERA:
            densidade_ar = limitar(1 - foguete.altitude / ALTITUDE_ATMOSFERA, 0, 1)
            pressao = 0.5 * densidade_ar * (foguete.velocidade_vertical ** 2)
            if pressao > LIMITE_PRESSIONAMENTO:
                intensidade = limitar(
                    (pressao - LIMITE_PRESSIONAMENTO)
                    / (LIMITE_DANO_PRESSAO - LIMITE_PRESSIONAMENTO), 0, 1)
                cor = (255, int(210 - 120 * intensidade),
                       int(90 - 70 * intensidade))
                self.escrever_texto(f"MAX Q {int(pressao)}",
                                    self.fonte_media, cor,
                                    (LARGURA // 2, 60), True)

        # aviso de aproximação rápida
        if (ALTITUDE_LUA - 2000 <= foguete.altitude < ALTITUDE_LUA
                and foguete.velocidade_vertical > 30):
            self.escrever_texto(
                f"CUIDADO: APROXIMAÇÃO RÁPIDA ({foguete.velocidade_vertical:.0f} m/s)",
                self.fonte_media, (255, 80, 80), (LARGURA // 2, 90), True)

        # mensagens contextuais
        mensagem = None
        if foguete.combustivel[foguete.estagio] <= 0 and foguete.estagio < 2:
            mensagem = "Estágio vazio! Pressione ESPAÇO para descartá-lo"
        elif self.tempo_voo < 4 and foguete.altitude < 5:
            mensagem = "Segure ↑ para acelerar"
        if mensagem:
            self.escrever_texto(mensagem, self.fonte_media, (255, 230, 90),
                                (LARGURA // 2, 150), True)

    # ---- telas auxiliares ----

    def desenhar_menu(self):
        """Tela inicial: título, controles e recorde atual."""
        self.desenhar_estrelas(0.3)
        self.escrever_texto("MISSÃO LUA", self.fonte_grande, (255, 255, 255),
                            (LARGURA // 2, 160), True)
        self.escrever_texto(
            "Gerencie combustível, estágios e riscos até pousar na Lua",
            self.fonte_media, (170, 190, 230), (LARGURA // 2, 230), True)
        controles = [
            "↑ / W : acelerar (segure)       ← → / A D : manobrar",
            "ESPAÇO : descartar estágio       ↓ / S : frear no espaço",
            "Cuidado com vento, arrasto e Max Q na atmosfera",
            "Na aproximação: meteoros + precisa frear antes de pousar",
            "No pouso: velocidade vertical ≤ 22 e horizontal ≤ 30",
            "H : ver histórico de missões",
        ]
        for i, linha in enumerate(controles):
            self.escrever_texto(linha, self.fonte_pequena, (200, 200, 200),
                                (LARGURA // 2, 290 + i * 24), True)
        desenhar_foguete(self.tela, LARGURA // 2, 520, 0,
                         0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 100))
        self.escrever_texto(f"Recorde atual: {self.recorde} pts",
                            self.fonte_media, (255, 220, 90),
                            (LARGURA // 2, 630), True)
        self.escrever_texto(
            "ENTER: começar        H: histórico        ESC: sair",
            self.fonte_media, (255, 220, 90), (LARGURA // 2, 675), True)

    def desenhar_cartas(self):
        """Tela de escolha da carta bônus entre as três sorteadas."""
        self.desenhar_estrelas(0.2)
        self.escrever_texto(f"RODADA {self.rodada}  -  Escolha uma carta",
                            self.fonte_media, (255, 255, 255),
                            (LARGURA // 2, 60), True)
        self.escrever_texto(
            f"Pontuação total: {self.pontuacao_total}   |   Recorde: {self.recorde}",
            self.fonte_pequena, (255, 220, 90), (LARGURA // 2, 100), True)
        for i, (nome, descricao, *_resto) in enumerate(self.cartas_disponiveis):
            retangulo = self.retangulo_carta(i)
            if retangulo.collidepoint(pygame.mouse.get_pos()):
                self.selecao = i
            cor = ((255, 220, 90) if i == self.selecao
                   else (90, 100, 140))
            retangulo_movido = (retangulo.move(0, -12) if i == self.selecao
                                else retangulo)
            pygame.draw.rect(self.tela, (25, 30, 55), retangulo_movido,
                             border_radius=14)
            pygame.draw.rect(self.tela, cor, retangulo_movido, 4,
                             border_radius=14)
            self.escrever_texto(str(i + 1), self.fonte_grande, cor,
                                (retangulo_movido.centerx,
                                 retangulo_movido.y + 55), True)
            self.escrever_texto(nome, self.fonte_media, (255, 255, 255),
                                (retangulo_movido.centerx,
                                 retangulo_movido.y + 140), True)
            self.quebrar_linha(descricao, retangulo_movido.x + 25,
                               retangulo_movido.y + 190,
                               retangulo_movido.w - 50)
        self.escrever_texto("← → para escolher, ENTER ou clique para confirmar",
                            self.fonte_pequena, (170, 170, 170),
                            (LARGURA // 2, 640), True)

    def quebrar_linha(self, texto, x, y, largura_maxima):
        """Desenha o texto quebrando em várias linhas se não couber
        na 'largura_maxima' informada."""
        palavras, linha = texto.split(), ""
        for palavra in palavras:
            if self.fonte_pequena.size(linha + palavra)[0] > largura_maxima:
                self.escrever_texto(linha, self.fonte_pequena,
                                    (200, 210, 230), (x, y))
                y += 24
                linha = ""
            linha += palavra + " "
        self.escrever_texto(linha, self.fonte_pequena, (200, 210, 230), (x, y))

    def desenhar_alocacao(self):
        """Tela de alocação: distribui pontos entre as quatro categorias."""
        self.desenhar_estrelas(0.2)
        self.escrever_texto("Montagem do foguete", self.fonte_media,
                            (255, 255, 255), (LARGURA // 2, 50), True)
        restantes = self.pontos_restantes()
        self.escrever_texto(
            f"Pontos restantes: {restantes}", self.fonte_media,
            (255, 220, 90) if restantes else (110, 230, 130),
            (LARGURA // 2, 95), True)
        for i, categoria in enumerate(CATEGORIAS):
            y = 150 + i * 80
            selecionada = i == self.selecao
            pygame.draw.rect(self.tela,
                             (30, 36, 64) if selecionada else (18, 22, 40),
                             (120, y, 720, 66), border_radius=10)
            if selecionada:
                pygame.draw.rect(self.tela, (255, 220, 90),
                                 (120, y, 720, 66), 3, border_radius=10)
            self.escrever_texto(NOMES_CATEGORIAS[categoria],
                                self.fonte_media, (255, 255, 255),
                                (140, y + 6))
            self.escrever_texto(DESCRICOES_CATEGORIAS[categoria],
                                self.fonte_pequena, (160, 170, 200),
                                (140, y + 38))
            self.escrever_texto(
                f"◀  {self.alocacao[categoria]:2d}  ▶", self.fonte_media,
                (255, 220, 90), (720, y + 18))
        a = self.alocacao
        fator_combustivel = ((1 + 0.15 * a["combustivel"])
                             * self.modificadores["capacidade_combustivel"])
        info = (f"Combustível total: "
                f"{sum(CAPACIDADE_COMBUSTIVEL) * fator_combustivel:.0f}   |   "
                f"Empuxo: x{(1 + 0.1 * a['motor']) * self.modificadores['empuxo']:.2f}   |   "
                f"Casco: {40 + 12 * a['escudo'] + self.modificadores['vida']}   |   "
                f"Carga: {a['carga']}")
        self.escrever_texto(info, self.fonte_pequena, (200, 210, 230),
                            (LARGURA // 2, 500), True)
        self.escrever_texto("↑ ↓ escolher   ← → alterar   ENTER confirmar",
                            self.fonte_pequena, (170, 170, 170),
                            (LARGURA // 2, 560), True)
        self.desenhar_bonus_ativos(590)

    def desenhar_bonus_ativos(self, y):
        """Mostra os bônus ativos acumulados das rodadas anteriores."""
        partes = []
        m = self.modificadores
        if m["pontos"]:
            partes.append(f"+{m['pontos']} pts")
        if m["capacidade_combustivel"] != 1:
            partes.append(f"tanque x{m['capacidade_combustivel']:.2f}")
        if m["consumo"] != 1:
            partes.append(f"consumo x{m['consumo']:.2f}")
        if m["vida"]:
            partes.append(f"casco +{m['vida']}")
        if m["empuxo"] != 1:
            partes.append(f"empuxo x{m['empuxo']:.2f}")
        if m["controle_lateral"] != 1:
            partes.append(f"RCS x{m['controle_lateral']:.2f}")
        if m["valor_carga"] != 1:
            partes.append(f"carga x{m['valor_carga']:.2f}")
        if m["massa_seca"] != 1:
            partes.append(f"massa x{m['massa_seca']:.2f}")
        texto = "Bônus ativos: " + (", ".join(partes) if partes else "nenhum")
        self.escrever_texto(texto, self.fonte_pequena, (130, 200, 255),
                            (LARGURA // 2, y), True)

    def desenhar_contagem(self):
        """Tela de contagem regressiva antes do lançamento."""
        self.desenhar_estrelas(0)
        pygame.draw.rect(self.tela, (60, 120, 60),
                         (0, Y_FOGUETE + 90, LARGURA, ALTURA))
        desenhar_foguete(self.tela, LARGURA // 2, Y_FOGUETE, 0, 0)
        numero = int(self.tempo_contagem) + 1
        self.escrever_texto(str(numero), self.fonte_gigante, (255, 255, 255),
                            (LARGURA // 2, 220), True)
        self.escrever_texto("Preparando para o lançamento...",
                            self.fonte_media, (200, 210, 230),
                            (LARGURA // 2, 340), True)

    def desenhar_pouso(self):
        """Tela do modo de pouso: mostra velocidade, altitude e plataforma."""
        tela = self.tela
        foguete = self.foguete
        tela.fill((5, 5, 15))
        self.desenhar_estrelas(0)
        pygame.draw.rect(tela, (150, 150, 155),
                         (0, Y_CHAO_LUA, LARGURA, ALTURA - Y_CHAO_LUA))
        pygame.draw.rect(tela, (80, 220, 120),
                         (self.plataforma_x - self.plataforma_largura / 2,
                          Y_CHAO_LUA, self.plataforma_largura, 8))
        self.escrever_texto("PLATAFORMA", self.fonte_pequena, (80, 220, 120),
                            (self.plataforma_x, Y_CHAO_LUA + 24), True)
        desenhar_foguete(tela, foguete.posicao_x,
                         Y_CHAO_LUA - foguete.altitude - 50,
                         foguete.estagio, foguete.queimando)
        self.escrever_texto("MODO DE POUSO", self.fonte_media, (255, 255, 255),
                            (LARGURA // 2, 20), True)
        ok_vertical = abs(foguete.velocidade_vertical) <= 22
        ok_horizontal = abs(foguete.velocidade_horizontal) <= 30
        self.escrever_texto(
            f"Vel. vertical: {foguete.velocidade_vertical:6.1f}",
            self.fonte_pequena,
            (110, 230, 130) if ok_vertical else (240, 90, 90), (16, 60))
        self.escrever_texto(
            f"Vel. horizontal: {foguete.velocidade_horizontal:6.1f}",
            self.fonte_pequena,
            (110, 230, 130) if ok_horizontal else (240, 90, 90), (16, 84))
        self.escrever_texto(f"Altura: {foguete.altitude:5.0f}",
                            self.fonte_pequena, (255, 255, 255), (16, 108))
        self.desenhar_barra(
            16, 140, 170, 14,
            foguete.combustivel[foguete.estagio]
            / foguete.capacidade[foguete.estagio],
            (255, 200, 60), f"E{foguete.estagio + 1}")
        if foguete.combustivel[foguete.estagio] <= 0 and foguete.estagio < 2:
            self.escrever_texto("Estágio vazio! ESPAÇO para descartar",
                                self.fonte_media, (255, 230, 90),
                                (LARGURA // 2, 80), True)
        self.escrever_texto("↑ frear   ← → ajustar posição",
                            self.fonte_pequena, (170, 170, 170),
                            (LARGURA // 2, 700), True)

    def desenhar_resultado(self):
        """Tela de resultado: pontuação, comparação com o recorde e atalhos."""
        r = self.resultado
        self.desenhar_estrelas(0.2)
        cor = (110, 230, 130) if r["sucesso"] else (240, 90, 90)
        self.escrever_texto(
            "MISSÃO CUMPRIDA!" if r["sucesso"] else "MISSÃO FALHOU",
            self.fonte_grande, cor, (LARGURA // 2, 70), True)
        self.escrever_texto(r["motivo"], self.fonte_media, (230, 230, 230),
                            (LARGURA // 2, 130), True)
        y = 190
        for rotulo, valor in r["linhas"]:
            self.escrever_texto(rotulo, self.fonte_media, (200, 210, 230),
                                (230, y))
            self.escrever_texto(f"+{valor}", self.fonte_media,
                                (255, 220, 90), (680, y))
            y += 42
        pygame.draw.line(self.tela, (120, 120, 140),
                         (230, y + 4), (760, y + 4), 2)
        self.escrever_texto("Pontos da rodada", self.fonte_media,
                            (255, 255, 255), (230, y + 16))
        self.escrever_texto(f"{r['pontos']}", self.fonte_media,
                            (255, 220, 90), (680, y + 16))
        self.escrever_texto(f"Pontuação total: {self.pontuacao_total}",
                            self.fonte_media, (130, 200, 255),
                            (LARGURA // 2, y + 70), True)

        # comparação com o recorde
        y_recorde = y + 115
        if self.novo_recorde:
            self.escrever_texto(
                f"★ NOVO RECORDE! ({r['pontos']} pts) ★",
                self.fonte_media, (255, 215, 0),
                (LARGURA // 2, y_recorde), True)
        elif self.recorde > 0:
            diferenca = r["pontos"] - self.recorde
            self.escrever_texto(
                f"Recorde: {self.recorde} pts   |   Diferença: {diferenca:+d}",
                self.fonte_media, (200, 200, 240),
                (LARGURA // 2, y_recorde), True)
        else:
            self.escrever_texto(
                "Primeira missão registrada no histórico!",
                self.fonte_media, (200, 200, 240),
                (LARGURA // 2, y_recorde), True)

        self.escrever_texto(
            "ENTER: próxima rodada      H: histórico      ESC: sair",
            self.fonte_pequena, (170, 170, 170),
            (LARGURA // 2, 700), True)

    def desenhar_historico(self):
        """Tela de histórico: lista as partidas passadas com cores por
        resultado. Usa break para limitar a VISIBLE_HISTORY linhas e
        continue para pular entradas corrompidas."""
        self.desenhar_estrelas(0.1)
        self.escrever_texto("HISTÓRICO DE MISSÕES", self.fonte_grande,
                            (255, 255, 255), (LARGURA // 2, 40), True)

        if not self.historico:
            self.escrever_texto("Nenhuma missão registrada ainda.",
                                self.fonte_media, (180, 180, 200),
                                (LARGURA // 2, 300), True)
            self.escrever_texto(f"Arquivo: {ARQUIVO_HISTORICO}",
                                self.fonte_pequena, (140, 140, 160),
                                (LARGURA // 2, 350), True)
            self.escrever_texto("ESC para voltar", self.fonte_pequena,
                                (170, 170, 170), (LARGURA // 2, 690), True)
            return

        # cabeçalho da tabela
        y_cabecalho = 110
        self.escrever_texto("Rodada", self.fonte_pequena, (200, 200, 220),
                            (60, y_cabecalho))
        self.escrever_texto("Data", self.fonte_pequena, (200, 200, 220),
                            (160, y_cabecalho))
        self.escrever_texto("Resultado", self.fonte_pequena, (200, 200, 220),
                            (420, y_cabecalho))
        self.escrever_texto("Motivo", self.fonte_pequena, (200, 200, 220),
                            (560, y_cabecalho))
        self.escrever_texto("Pontos", self.fonte_pequena, (200, 200, 220),
                            (860, y_cabecalho))
        pygame.draw.line(self.tela, (100, 100, 130),
                         (60, y_cabecalho + 22), (900, y_cabecalho + 22), 1)

        # linhas do histórico (mais recentes primeiro)
        mostradas = 0
        for entrada in reversed(self.historico):
            if mostradas >= HISTORICO_VISIVEL:
                break            # BREAK: tela cheia, para de listar
            if not isinstance(entrada, dict) or "score" not in entrada:
                continue         # CONTINUE: entrada corrompida, pula
            y = 140 + mostradas * 34
            ok = bool(entrada.get("ok"))
            cor = (110, 230, 130) if ok else (240, 90, 90)
            status = "CUMPRIDA" if ok else "FALHOU"
            pontos = entrada.get("score", 0)
            eh_recorde = (pontos == self.recorde and self.recorde > 0)
            cor_pontos = (255, 215, 0) if eh_recorde else cor
            self.escrever_texto(f"#{entrada.get('rnd', '?')}",
                                self.fonte_pequena, (200, 200, 220), (60, y))
            self.escrever_texto(entrada.get("date", "?"), self.fonte_pequena,
                                (200, 200, 220), (160, y))
            self.escrever_texto(status, self.fonte_pequena, cor, (420, y))
            motivo = entrada.get("reason", "?")
            if len(motivo) > 28:
                motivo = motivo[:27] + "…"
            self.escrever_texto(motivo, self.fonte_pequena,
                                (180, 180, 200), (560, y))
            self.escrever_texto(f"{pontos}{' ★' if eh_recorde else ''}",
                                self.fonte_pequena, cor_pontos, (860, y))
            mostradas += 1

        # rodapé com estatísticas
        total = len(self.historico)
        vitorias = sum(1 for e in self.historico if e.get("ok"))
        derrotas = total - vitorias
        rodape = (f"Total: {total}   |   Cumpridas: {vitorias}   |   "
                  f"Falhas: {derrotas}   |   Recorde: {self.recorde} ★")
        self.escrever_texto(rodape, self.fonte_pequena, (130, 200, 255),
                            (LARGURA // 2, 640), True)
        self.escrever_texto(f"Arquivo: {ARQUIVO_HISTORICO}      ESC para voltar",
                            self.fonte_pequena, (170, 170, 170),
                            (LARGURA // 2, 690), True)

    # ---- laço principal ----

    def executar(self):
        """Laço principal: processa eventos, atualiza o estado e desenha."""
        while True:
            dt = min(self.relogio.tick(QUADROS_POR_SEGUNDO) / 1000, 0.05)
            for evento in pygame.event.get():
                if evento.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit()
                elif evento.type == pygame.KEYDOWN:
                    self.ao_pressionar_tecla(evento.key)
                elif evento.type == pygame.MOUSEBUTTONDOWN and evento.button == 1:
                    self.ao_clicar(evento.pos)
            self.atualizar(dt)
            self.desenhar()

if __name__ == "__main__":
    Jogo().executar()