"""Integration and UI tests for the ProtocolGuard Streamlit frontend."""
import json
import os
import sys

import pytest
from streamlit.testing.v1 import AppTest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.dfa import InvalidSymbolError
from core.verifier import ProtocolVerifier
from frontend.report_utils import (
    build_dfa_from_inputs,
    parse_csv_items,
    parse_transitions_text,
    serialize_report_to_json,
)
from frontend.scenarios import (
    build_deadlock_failure_scenario,
    build_deadlock_free_scenario,
)
from frontend.visualizer import render_dfa_svg, render_product_svg


def test_scenario_a_deadlock_free_runs_real_verifier() -> None:
    name, participants, proto = build_deadlock_free_scenario()
    report = ProtocolVerifier(
        participants, communication_protocol=proto, name=name
    ).verify()

    assert report.verification_status == "VERIFIED"
    assert report.passed is True
    assert report.deadlock_free is True
    assert report.total_unreachable_states > 0
    assert len(report.timeout_events) == 1
    assert len(report.retransmission_attempts) == 1
    assert report.failed_communications == []


def test_scenario_b_deadlock_and_failure_runs_real_verifier() -> None:
    name, participants, proto = build_deadlock_failure_scenario()
    report = ProtocolVerifier(
        participants, communication_protocol=proto, name=name
    ).verify()

    assert report.verification_status == "FAILED_DEADLOCK_AND_COMMUNICATION"
    assert report.passed is False
    assert report.deadlock_free is False
    assert len(report.deadlock_states) >= 1
    assert len(report.authentication_violations) == 1
    assert len(report.failed_communications) == 1


def test_input_parsing_and_dfa_builder_validation() -> None:
    assert parse_csv_items("q0, q1, q0, q2") == ["q0", "q1", "q2"]
    assert parse_transitions_text("q0, req -> q1\nq1, ack, q2") == [
        ("q0", "req", "q1"),
        ("q1", "ack", "q2"),
    ]

    dfa = build_dfa_from_inputs(
        name="Client",
        states_text="q0, q1",
        alphabet_text="req",
        initial_state="q0",
        accepting_states=["q1"],
        transitions_text="q0, req -> q1",
    )
    assert dfa.accepts(["req"]) is True

    with pytest.raises(ValueError, match="Line 1"):
        parse_transitions_text("bad_line_without_arrow")

    with pytest.raises(InvalidSymbolError):
        build_dfa_from_inputs(
            name="BadDFA",
            states_text="q0, q1",
            alphabet_text="req",
            initial_state="q0",
            accepting_states=["q1"],
            transitions_text="q0, unknown_sym -> q1",
        )


def test_report_json_serialization_and_svg_visualizers() -> None:
    name, participants, proto = build_deadlock_failure_scenario()
    verifier = ProtocolVerifier(
        participants, communication_protocol=proto, name=name
    )
    report = verifier.verify()

    json_text = serialize_report_to_json(report)
    parsed = json.loads(json_text)
    assert parsed["verification_status"] == "FAILED_DEADLOCK_AND_COMMUNICATION"
    assert parsed["num_participants"] == 2
    assert len(parsed["deadlock_states"]) >= 1

    dfa_svg = render_dfa_svg(participants[0])
    assert "<svg" in dfa_svg and "c0" in dfa_svg

    product_svg = render_product_svg(
        verifier.product_automaton,
        verifier.get_transition_graph(),
        report,
        include_unreachable=True,
    )
    assert "<svg" in product_svg
    assert "DEADLOCK" in product_svg


def test_streamlit_app_smoke_and_scenario_switching() -> None:
    app_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "streamlit_app.py",
    )
    at = AppTest.from_file(app_path, default_timeout=15)
    at.run()

    assert not at.exception
    assert any("VERIFIED" in m.value for m in at.success)

    # Switch to Scenario B via sidebar button
    scenario_b_btn = next(
        b for b in at.sidebar.button if "Scenario B" in b.label
    )
    scenario_b_btn.click().run()

    assert not at.exception
    assert any(
        "FAILED_DEADLOCK_AND_COMMUNICATION" in m.value for m in at.error
    )
