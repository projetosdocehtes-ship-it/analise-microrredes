import json

import pytest

from microrredes.analises.transitorio_ilhamento_fv import TransitorioIlhamentoFV


def _entrada(tmp_path, conectado_rede=True):
    caminho = tmp_path / "cenario_fv_ilhamento.json"
    documento = {
        "conectado_rede": conectado_rede,
        "Config_Simulacao": [{"Passo_sim": 0.01, "Tempo_sim": 4.0}],
        "estudos": {"transitorio": {"carga_kw": 8.0, "pv_kwp": 12.2}},
        "eventos": [{"tipo": "ilhamento_fv", "inicio_s": 2.0}],
    }
    caminho.write_text(json.dumps(documento), encoding="utf-8")
    return caminho


def test_ilhamento_fv_grid_following_desliga_e_registra_deficit(tmp_path):
    resultado = TransitorioIlhamentoFV(_entrada(tmp_path)).executar()
    serie = resultado["serie_temporal"]
    antes = next(i for i, instante in enumerate(serie["tempo_s"]) if instante >= 1.5)
    depois = next(i for i, instante in enumerate(serie["tempo_s"]) if instante >= 3.0)

    assert resultado["tipo_analise"] == "transitorio_reduzido_ilhamento_fv"
    assert resultado["modelo"] == "inversor_grid_following_com_desligamento_anti_ilhamento"
    assert serie["rede_ativa"][antes] == 1
    assert serie["rede_ativa"][depois] == 0
    assert serie["pv_kw"][depois] < 0.01
    assert serie["rede_kw"][depois] == pytest.approx(0.0, abs=0.01)
    assert serie["deficit_kw"][depois] == pytest.approx(8.0, abs=0.02)
    assert serie["tensao_pcc_pu"][depois] == pytest.approx(0.0, abs=0.01)
    assert resultado["resumo"]["energia_deficit_kwh"] > 0.0


def test_ilhamento_fv_grid_forming_sustenta_carga_dentro_da_potencia_pv(tmp_path):
    entrada = _entrada(tmp_path)
    documento = json.loads(entrada.read_text(encoding="utf-8"))
    documento["estudos"]["transitorio"]["modo_inversor"] = "grid_forming"
    entrada.write_text(json.dumps(documento), encoding="utf-8")

    resultado = TransitorioIlhamentoFV(entrada).executar()
    serie = resultado["serie_temporal"]
    depois = next(i for i, instante in enumerate(serie["tempo_s"]) if instante >= 3.0)

    assert resultado["premissas"]["formacao_rede"] is True
    assert serie["pv_kw"][depois] > serie["carga_kw"][depois]
    assert serie["deficit_kw"][depois] == pytest.approx(0.0)
    assert serie["tensao_pcc_pu"][depois] == pytest.approx(1.0)
    assert serie["frequencia_hz"][depois] == pytest.approx(60.0)
    assert resultado["resumo"]["energia_deficit_kwh"] == pytest.approx(0.0)
    assert resultado["resumo"]["tempo_suporte_ilhado_s"] > 1.0


def test_corte_previo_mantem_cargas_prioritarias_no_ilhamento(tmp_path):
    entrada = _entrada(tmp_path)
    documento = json.loads(entrada.read_text(encoding="utf-8"))
    estudo = documento["estudos"]["transitorio"]
    estudo.update({
        "modo_inversor": "grid_forming", "carga_kw": 15.0,
        "carga_prioritaria_kw": 8.0, "carga_nao_prioritaria_kw": 7.0,
        "corte_carga_antes_ilhamento_s": 1.5,
    })
    documento["eventos"].insert(0, {"tipo": "corte_carga", "inicio_s": 1.5})
    entrada.write_text(json.dumps(documento), encoding="utf-8")

    resultado = TransitorioIlhamentoFV(entrada).executar()
    serie = resultado["serie_temporal"]
    depois = next(i for i, instante in enumerate(serie["tempo_s"]) if instante >= 3.0)

    assert resultado["evento"]["corte_carga_s"] == pytest.approx(1.5)
    assert resultado["resumo"]["potencia_carga_cortada_kw"] == pytest.approx(7.0)
    assert serie["carga_kw"][depois] == pytest.approx(8.0)
    assert serie["deficit_kw"][depois] == pytest.approx(0.0)
    assert serie["tensao_pcc_pu"][depois] == pytest.approx(1.0)
    assert resultado["resumo"]["energia_carga_prioritaria_atendida_na_ilha_kwh"] > 0.0


def test_corte_de_carga_precisa_anteceder_ilhamento(tmp_path):
    entrada = _entrada(tmp_path)
    documento = json.loads(entrada.read_text(encoding="utf-8"))
    documento["estudos"]["transitorio"].update({
        "modo_inversor": "grid_forming", "carga_kw": 15.0,
        "carga_prioritaria_kw": 8.0, "carga_nao_prioritaria_kw": 7.0,
        "corte_carga_antes_ilhamento_s": 2.0,
    })
    entrada.write_text(json.dumps(documento), encoding="utf-8")
    with pytest.raises(ValueError, match="antes do ilhamento"):
        TransitorioIlhamentoFV(entrada).executar()


def test_ilhamento_fv_exige_rede_conectada_no_inicio(tmp_path):
    with pytest.raises(ValueError, match="iniciar conectado"):
        TransitorioIlhamentoFV(_entrada(tmp_path, conectado_rede=False)).executar()
