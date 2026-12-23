"""Cálculo tarifário dos perfis horários de regime permanente."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from ..dados.tarifas_aneel import TarifaSnapshot
from .fundamentais import AnaliseFundamental, PerfilConsumo


def analisar_economia_rede(
    resultado_regime: dict[str, Any],
    tarifas: TarifaSnapshot,
    icms: float = 0.0,
    horario_ponta: str = "18:00-21:00",
) -> dict[str, Any]:
    """Compara a fatura com FV/BESS à mesma carga sem geração local."""
    if not resultado_regime.get("rede", {}).get("conectado_rede", True):
        raise ValueError("A análise econômica da rede exige conectado_rede=true.")
    inicio, fim = _intervalo_ponta(horario_ponta)
    meses: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "cenario": [0.0, 0.0, 0.0, 0.0],
        "base": [0.0, 0.0, 0.0, 0.0],
        "exportacao_kwh": 0.0,
    })

    for passo in resultado_regime.get("passos_horarios", []):
        timestamp = datetime.fromisoformat(str(passo["timestamp"]))
        chave = timestamp.strftime("%Y-%m")
        ponta = timestamp.weekday() < 5 and (
            inicio <= timestamp.hour < fim if inicio < fim
            else timestamp.hour >= inicio or timestamp.hour < fim
        )
        energia_i, demanda_i = (0, 2) if ponta else (1, 3)
        rede_kw = float(passo.get("rede_kw", 0.0))
        importacao_kw = max(rede_kw, 0.0)
        demanda_base_kw = max(
            float(passo.get("demanda_total_kw", passo.get("demanda_kw", 0.0))), 0.0
        )
        dados = meses[chave]
        dados["cenario"][energia_i] += importacao_kw
        dados["cenario"][demanda_i] = max(dados["cenario"][demanda_i], importacao_kw)
        dados["base"][energia_i] += demanda_base_kw
        dados["base"][demanda_i] = max(dados["base"][demanda_i], demanda_base_kw)
        dados["exportacao_kwh"] += max(-rede_kw, 0.0)

    analise = AnaliseFundamental(tarifas, icms=icms)
    modalidades: dict[str, Any] = {}
    meses_resultado: dict[str, Any] = {}
    exportada = sum(dados["exportacao_kwh"] for dados in meses.values())
    campos = ("consumo_sem_icms", "icms_sobre_consumo", "consumo_com_icms", "demanda", "custo_total")
    for modalidade in ("azul", "verde"):
        somas = dict.fromkeys(campos, 0.0)
        base_somas = dict.fromkeys(campos, 0.0)
        por_mes: dict[str, Any] = {}
        calcular = analise.custo_azul if modalidade == "azul" else analise.custo_verde
        for mes, dados in sorted(meses.items()):
            cenario = calcular(PerfilConsumo(*dados["cenario"]))
            base = calcular(PerfilConsumo(*dados["base"]))
            for campo in campos:
                somas[campo] += cenario[campo]
                base_somas[campo] += base[campo]
            por_mes[mes] = {
                "cenario": cenario,
                "base_sem_fv_bess": base,
                "economia_operacional_rs": round(base["custo_total"] - cenario["custo_total"], 6),
                "energia_exportada_kwh_sem_credito": round(dados["exportacao_kwh"], 6),
            }
        economia = base_somas["custo_total"] - somas["custo_total"]
        modalidades[modalidade] = {
            "cenario": {campo: round(valor, 6) for campo, valor in somas.items()},
            "base_sem_fv_bess": {campo: round(valor, 6) for campo, valor in base_somas.items()},
            "economia_operacional_rs": round(economia, 6),
            "economia_operacional_percentual": round(100.0 * economia / base_somas["custo_total"], 6) if base_somas["custo_total"] else 0.0,
            "energia_exportada_kwh_sem_credito": round(exportada, 6),
        }
        meses_resultado[modalidade] = por_mes

    melhor = min(modalidades, key=lambda nome: modalidades[nome]["cenario"]["custo_total"])
    return {
        "analise": "economica_rede_por_perfil_horario",
        "moeda": "BRL",
        "fonte_tarifas": tarifas.to_dict(),
        "icms_aliquota": icms,
        "horario_ponta_dias_uteis": horario_ponta,
        "horizonte_horas": len(resultado_regime.get("passos_horarios", [])),
        "modalidades": modalidades,
        "melhor_modalidade_cenario": melhor,
        "meses": meses_resultado,
        "premissas": {
            "base_comparacao": "mesma demanda simulada sem geração FV nem BESS",
            "demanda_tarifada": "pico de importação do período em cada posto",
            "fim_de_semana": "todas as horas classificadas fora de ponta",
            "exportacao": "energia exportada é informada, mas crédito SCEE não é calculado",
            "investimento": "CAPEX e OPEX de FV/BESS não foram informados nem incluídos",
            "periodo_24h": "valores representam o dia simulado; a demanda é aplicada uma vez no mês do timestamp",
            "feriados": "não são identificados; usa-se o dia da semana do timestamp",
        },
    }


def _intervalo_ponta(valor: str) -> tuple[int, int]:
    try:
        inicio_texto, fim_texto = valor.split("-", maxsplit=1)
        inicio = int(inicio_texto.strip().split(":", maxsplit=1)[0])
        fim = int(fim_texto.strip().split(":", maxsplit=1)[0])
    except (AttributeError, ValueError) as exc:
        raise ValueError("horario_ponta deve usar o formato HH:MM-HH:MM.") from exc
    if not 0 <= inicio < 24 or not 0 <= fim < 24 or inicio == fim:
        raise ValueError("horario_ponta deve delimitar um intervalo válido dentro do dia.")
    return inicio, fim


__all__ = ["analisar_economia_rede"]
