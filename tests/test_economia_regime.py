from datetime import date

import pytest

from microrredes.analises.economia_regime import analisar_economia_rede
from microrredes.dados.tarifas_aneel import TarifaSnapshot


@pytest.fixture
def snapshot():
    return TarifaSnapshot(
        distribuidora="TESTE",
        grupo="A4",
        vigencia_inicio=date(2026, 1, 1),
        vigencia_fim=None,
        fonte="teste",
        consultado_em_utc="2026-12-22T00:00:00+00:00",
        registros_consultados=1,
        azul={
            "tusd_ponta_demanda": 10.0,
            "tusd_fora_ponta_demanda": 5.0,
            "tusd_ponta_consumo": 0.2,
            "tusd_fora_ponta_consumo": 0.1,
            "te_ponta": 0.3,
            "te_fora_ponta": 0.2,
        },
        verde={
            "tusd_demanda": 7.0,
            "tusd_ponta_consumo": 0.2,
            "tusd_fora_ponta_consumo": 0.1,
            "te_ponta": 0.4,
            "te_fora_ponta": 0.2,
        },
    )


def test_economia_compara_importacao_com_base_sem_fv_bess(snapshot):
    resultado = {
        "rede": {"conectado_rede": True},
        "passos_horarios": [
            {"timestamp": "2025-01-06T18", "demanda_total_kw": 10.0, "rede_kw": 5.0},
            {"timestamp": "2025-01-06T19", "demanda_total_kw": 8.0, "rede_kw": -1.0},
            {"timestamp": "2025-01-06T22", "demanda_total_kw": 6.0, "rede_kw": 3.0},
        ],
    }

    analise = analisar_economia_rede(resultado, snapshot, icms=0.19)

    assert analise["modalidades"]["azul"]["economia_operacional_rs"] > 0.0
    assert analise["modalidades"]["verde"]["economia_operacional_rs"] > 0.0
    assert analise["modalidades"]["azul"]["energia_exportada_kwh_sem_credito"] == 1.0
    assert "crédito SCEE" in analise["premissas"]["exportacao"]
    assert analise["fonte_tarifas"]["fonte"] == "teste"


def test_economia_rejeita_regime_ilhado(snapshot):
    with pytest.raises(ValueError, match="conectado_rede=true"):
        analisar_economia_rede({"rede": {"conectado_rede": False}, "passos_horarios": []}, snapshot)
