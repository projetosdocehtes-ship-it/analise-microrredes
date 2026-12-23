"""Modelo transitório reduzido para ilhamento de sistemas FV."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np


class TransitorioIlhamentoFV:
    """Simula perda da rede para inversor grid-following ou grid-forming."""

    def __init__(self, entrada: str | Path, saida: str | Path | None = None) -> None:
        self.entrada = Path(entrada)
        self.saida = Path(saida) if saida is not None else None

    def executar(self) -> dict[str, Any]:
        caminho = self.entrada.expanduser().resolve()
        documento = json.loads(caminho.read_text(encoding="utf-8"))
        if not bool(documento.get("conectado_rede", False)):
            raise ValueError("O ensaio de ilhamento deve iniciar conectado à rede.")
        simulacao = (documento.get("Config_Simulacao") or [{}])[0]
        estudo = (documento.get("estudos") or {}).get("transitorio") or {}
        passo = float(estudo.get("Passo_sim", simulacao.get("Passo_sim", 0.01)))
        duracao = float(estudo.get("Tempo_sim", simulacao.get("Tempo_sim", 6.0)))
        if passo <= 0 or duracao <= passo:
            raise ValueError("Passo_sim deve ser positivo e Tempo_sim maior que um passo.")
        evento = self._evento(documento, "ilhamento_fv")
        inicio = float(evento["inicio_s"])
        if not 0 <= inicio < duracao:
            raise ValueError("inicio_s do ilhamento deve estar dentro do horizonte simulado.")
        fim = min(duracao, inicio + float(evento["duracao_s"])) if evento.get("duracao_s") is not None else duracao
        if fim <= inicio:
            raise ValueError("duracao_s do ilhamento deve ser positiva.")

        modo = self._modo_inversor(documento, estudo)
        grid_forming = modo == "grid_forming"
        pv_nominal = self._potencia_fv(documento, estudo)
        carga_total = self._potencia_carga(documento, estudo)
        if pv_nominal <= 0 or carga_total <= 0:
            raise ValueError("O cenário precisa de potência FV e carga positivas.")

        corte_s = estudo.get("corte_carga_antes_ilhamento_s")
        if corte_s is None:
            corte_evento = self._evento(documento, "corte_carga", obrigatorio=False)
            corte_s = corte_evento["inicio_s"] if corte_evento else None
        carga_prioritaria = float(estudo.get("carga_prioritaria_kw", carga_total))
        carga_nao_prioritaria = float(estudo.get("carga_nao_prioritaria_kw", max(carga_total - carga_prioritaria, 0)))
        if corte_s is not None:
            corte_s = float(corte_s)
            if not 0 <= corte_s < inicio:
                raise ValueError("O corte de cargas não prioritárias deve ocorrer antes do ilhamento.")
            if min(carga_prioritaria, carga_nao_prioritaria) < 0:
                raise ValueError("As potências das cargas prioritária e não prioritária não podem ser negativas.")
            if not math.isclose(carga_prioritaria + carga_nao_prioritaria, carga_total, abs_tol=1e-6):
                raise ValueError("carga_kw deve ser igual à soma das cargas prioritária e não prioritária.")

        n = int(round(duracao / passo))
        tempo = np.arange(n, dtype=float) * passo
        ilha = (tempo >= inicio) & (tempo < fim)
        rede_ativa = ~ilha
        carga_alvo = np.full(n, carga_total)
        carga_cortada = np.zeros(n)
        if corte_s is not None:
            carga_alvo[tempo >= corte_s] = carga_prioritaria
            carga_cortada[tempo >= corte_s] = carga_nao_prioritaria
        carga = self._primeira_ordem(carga_alvo, tempo, 0.08)

        pv_alvo = np.full(n, pv_nominal if grid_forming else 0.0)
        if not grid_forming:
            pv_alvo[rede_ativa] = pv_nominal
        pv = self._primeira_ordem(pv_alvo, tempo, 0.04)
        rede = self._primeira_ordem(np.where(rede_ativa, carga - pv, 0.0), tempo, 0.02)
        rede = np.where(rede_ativa, rede, 0.0)
        pv_utilizavel = pv if grid_forming else np.where(rede_ativa, pv, 0.0)
        deficit = np.maximum(carga - pv_utilizavel - rede, 0.0)

        tensao_alvo = rede_ativa.astype(float)
        frequencia_alvo = np.where(rede_ativa, 60.0, 0.0)
        if grid_forming:
            capacidade_suficiente = pv >= carga
            tensao_alvo = np.where(ilha & capacidade_suficiente, 1.0, tensao_alvo)
            frequencia_alvo = np.where(ilha & capacidade_suficiente, 60.0, frequencia_alvo)
        tensao = self._primeira_ordem(tensao_alvo.astype(float), tempo, 0.02, inicial=1.0)
        frequencia = self._primeira_ordem(frequencia_alvo.astype(float), tempo, 0.08, inicial=60.0)
        corrente = np.abs(rede) * 1000 / (math.sqrt(3) * 380)
        atendida = np.maximum(carga - deficit, 0.0)
        mascara_ilha = ilha.astype(float)
        suporte_ok = ilha & (tensao >= 0.9) & (deficit <= 1e-6)

        resultado = {
            "tipo_analise": "transitorio_reduzido_ilhamento_fv",
            "modelo": (
                "inversor_grid_forming_com_potencia_fv_constante_no_horizonte"
                if grid_forming else "inversor_grid_following_com_desligamento_anti_ilhamento"
            ),
            "arquivo_entrada": str(caminho),
            "premissas": {
                "perda_rede": "desconexão sustentada no evento configurado",
                "resposta_fv": (
                    "grid-forming mantém tensão e frequência enquanto a potência FV cobre a carga"
                    if grid_forming else "grid-following desliga ao detectar a ilha"
                ),
                "formacao_rede": grid_forming,
                "potencia_fv_disponivel_constante_durante_horizonte": grid_forming,
                "corte_carga": "carga não prioritária desligada antes da perda da rede" if corte_s is not None else None,
                "limite": "resposta de primeira ordem; não é EMT trifásico, não valida controles detalhados, "
                          "variação solar, operação noturna ou duração longa da ilha",
            },
            "evento": {"tipo": "ilhamento_fv", "inicio_s": inicio, "fim_s": fim,
                       "duracao_s": fim - inicio, "corte_carga_s": corte_s},
            "parametros": {"passo_s": passo, "duracao_s": duracao, "numero_passos": n,
                           "modo_inversor": modo, "pv_nominal_kw": pv_nominal,
                           "carga_total_inicial_kw": carga_total, "carga_prioritaria_kw": carga_prioritaria,
                           "carga_nao_prioritaria_kw": carga_nao_prioritaria},
            "resumo": {
                "energia_fv_antes_do_ilhamento_kwh": self._integrar(pv * rede_ativa, tempo) / 3600,
                "energia_fv_gerada_na_ilha_kwh": self._integrar(pv * mascara_ilha, tempo) / 3600,
                "energia_importada_rede_kwh": self._integrar(np.maximum(rede, 0), tempo) / 3600,
                "energia_exportada_rede_kwh": self._integrar(np.maximum(-rede, 0), tempo) / 3600,
                "energia_atendida_na_ilha_kwh": self._integrar(atendida * mascara_ilha, tempo) / 3600,
                "energia_carga_prioritaria_atendida_na_ilha_kwh": self._integrar(
                    np.minimum(atendida, carga_prioritaria) * mascara_ilha, tempo
                ) / 3600,
                "energia_deficit_kwh": self._integrar(deficit * mascara_ilha, tempo) / 3600,
                "deficit_maximo_kw": float(np.max(deficit * mascara_ilha)),
                "potencia_carga_cortada_kw": float(np.max(carga_cortada)),
                "tempo_corte_carga_s": corte_s,
                "tempo_suporte_ilhado_s": float(np.count_nonzero(suporte_ok) * passo),
                "tensao_pcc_min_pu": float(np.min(tensao)),
                "tensao_pcc_max_pu": float(np.max(tensao)),
                "frequencia_min_hz": float(np.min(frequencia)),
                "frequencia_max_hz": float(np.max(frequencia)),
                "corrente_pcc_max_a": float(np.max(corrente)),
            },
            "serie_temporal": {
                "tempo_s": tempo.tolist(), "ilhamento_ativo": ilha.astype(int).tolist(),
                "rede_ativa": rede_ativa.astype(int).tolist(), "pv_kw": pv.tolist(),
                "carga_kw": carga.tolist(), "carga_cortada_kw": carga_cortada.tolist(),
                "rede_kw": rede.tolist(), "deficit_kw": deficit.tolist(),
                "tensao_pcc_pu": tensao.tolist(), "frequencia_hz": frequencia.tolist(),
                "corrente_pcc_a": corrente.tolist(),
            },
        }
        if self.saida is not None:
            destino = self.saida.expanduser().resolve()
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
            resultado["arquivo_saida"] = str(destino)
        return resultado

    @staticmethod
    def _evento(documento: dict[str, Any], tipo: str, obrigatorio: bool = True) -> dict[str, Any] | None:
        for evento in documento.get("eventos") or []:
            if isinstance(evento, dict) and str(evento.get("tipo", "")).strip().lower() == tipo:
                if evento.get("inicio_s") is None:
                    raise ValueError(f"O evento {tipo} precisa de inicio_s.")
                return evento
        if obrigatorio:
            raise ValueError(f"Informe um evento tipo {tipo} em eventos.")
        return None

    @staticmethod
    def _modo_inversor(documento: dict[str, Any], estudo: dict[str, Any]) -> str:
        inversores = documento.get("inversor_info") or []
        inversor = inversores[0] if inversores else {}
        valor = str(estudo.get("modo_inversor", inversor.get("tipo_controle", "grid_following"))).lower()
        aliases = {"grid-following": "grid_following", "grid-forming": "grid_forming",
                   "formador": "grid_forming", "formador_de_rede": "grid_forming", "seguidor": "grid_following"}
        modo = aliases.get(valor.strip(), valor.strip())
        if modo not in {"grid_following", "grid_forming"}:
            raise ValueError("modo_inversor deve ser 'grid_following' ou 'grid_forming'.")
        return modo

    @staticmethod
    def _potencia_fv(documento: dict[str, Any], estudo: dict[str, Any]) -> float:
        if estudo.get("pv_kwp") is not None:
            nominal = float(estudo["pv_kwp"])
        else:
            paineis = documento.get("painel_info") or []
            painel = paineis[0] if paineis else {}
            quantidade = painel.get("quantidade", 1)
            total = math.prod(max(int(item), 1) for item in quantidade) if isinstance(quantidade, list) else max(int(quantidade), 1)
            nominal = float(painel.get("Pmp", 0)) * total / 1000
        inversores = documento.get("inversor_info") or []
        if inversores:
            inversor = inversores[0]
            nominal *= float(inversor.get("Eficiencia", 1))
            limite = float(inversor.get("Out_Pmax", 0))
            if limite > 0:
                nominal = min(nominal, limite)
        return nominal

    @staticmethod
    def _potencia_carga(documento: dict[str, Any], estudo: dict[str, Any]) -> float:
        if estudo.get("carga_kw") is not None:
            return float(estudo["carga_kw"])
        return sum(
            float(c.get("potencia_transitoria_kw", float(c.get("s_instalada", 0)) / 1000 * float(c.get("fp", 1))))
            for c in documento.get("cargas_info") or []
        )

    @staticmethod
    def _primeira_ordem(alvo: np.ndarray, tempo: np.ndarray, tau_s: float, inicial: float | None = None) -> np.ndarray:
        saida = np.empty_like(alvo)
        saida[0] = float(alvo[0]) if inicial is None else inicial
        if len(tempo) < 2:
            return saida
        alpha = 1 - np.exp(-float(tempo[1] - tempo[0]) / tau_s)
        for i in range(1, len(alvo)):
            saida[i] = saida[i - 1] + alpha * (alvo[i] - saida[i - 1])
        return saida

    @staticmethod
    def _integrar(valores: np.ndarray, tempo: np.ndarray) -> float:
        trapezoid = getattr(np, "trapezoid", None)
        if trapezoid is None:
            trapezoid = np.trapz
        return float(trapezoid(valores, tempo))
