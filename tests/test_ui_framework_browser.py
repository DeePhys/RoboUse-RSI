"""Framework lights follow recorded chronology and live call lifetimes."""

import json

from test_ui4_browser import set_method
from test_ui4_role_streams_browser import record_call
from test_ui_browser import browser as browser

from openrsi.runtime.recording import ExperimentRecorder


def workspace(client, follow=True):
    client.evaluate(f"location.href={json.dumps(client.dashboard_server.url + '/?run=run')}")
    client.wait(
        "document.querySelectorAll('#framework-nodes .fw-node').length === 5 && typeof state !== 'undefined' && state.cursor !== '' && !state.more"
    )
    assert not client.evaluate("document.querySelector('#framework-view')")
    # Live-activity cases deliberately opt in; opening the workspace is paused.
    if follow:
        client.evaluate("document.querySelector('#framework-follow').click()")


def seek(client, position):
    client.evaluate(
        f"document.querySelector('#framework-seek').value={position}; document.querySelector('#framework-seek').dispatchEvent(new Event('input'))"
    )


def active(client):
    return client.evaluate(
        "[...document.querySelectorAll('.fw-node.active')].map(node=>node.dataset.module)"
    )


def io_sections(client):
    return client.evaluate(
        "Object.fromEntries([...document.querySelectorAll('#framework-io .fw-io-block')].map(section=>[section.querySelector('h4 > span').textContent,{text:section.querySelector('.fw-io-summary').textContent,context:section.querySelector('.fw-io-context')?.textContent || '',boundary:section.querySelector('.fw-io-boundary').textContent}]))"
    )


def test_original_framework_position_activity_and_saved_io(browser):
    client, episode = browser
    set_method(episode, "RoboICL")
    episode.event("runtime", "context_window", data={"record": {"turn": 2, "retained_chunks": 7}})
    record_call(
        episode,
        "policy",
        "predict_actions",
        "policy-only",
        {"instruction": "Fold the cloth"},
        None,
        "policy",
    )
    workspace(client)
    seek(client, "document.querySelector('#framework-seek').max")
    assert active(client) == ["execution"]
    assert client.evaluate(
        "document.querySelector('#scene').compareDocumentPosition(document.querySelector('#framework')) & Node.DOCUMENT_POSITION_FOLLOWING"
    )
    assert client.evaluate(
        "document.querySelector('#framework').compareDocumentPosition(document.querySelector('.activity-workspace')) & Node.DOCUMENT_POSITION_FOLLOWING"
    )
    assert client.evaluate("document.querySelectorAll('.fw-links [data-flow]').length") == 6
    assert not client.evaluate("document.querySelector('.fw-node[data-module=environment]')")
    assert not client.evaluate(
        "document.querySelector('.fw-node[data-module=learning]').classList.contains('active')"
    )
    client.evaluate("document.querySelector('#framework-previous').click()")
    assert active(client) == ["execution"]
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#framework-io').innerText"
    )
    client.evaluate("document.querySelector('#framework-inspect').click()")
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#framework-detail-body').innerText"
    )
    assert "No data provided for this call" not in client.evaluate(
        "document.querySelector('#framework-detail-body').innerText"
    )
    client.evaluate(
        "document.querySelector('#framework-dialog').close(); document.querySelector('#framework-previous').click()"
    )
    assert active(client) == ["context"]
    client.evaluate("document.querySelector('.fw-node[data-module=context]').click()")
    assert "Retained chunks: 7" in io_sections(client)["Output"]["text"]
    assert io_sections(client)["Input"]["boundary"] == "To: Not recorded"
    assert io_sections(client)["Input"]["text"] == "No separate input was saved with this record."
    assert io_sections(client)["Output"]["boundary"] == "From: Runtime"
    client.evaluate("document.querySelector('#framework-inspect').click()")
    assert (
        "only"
        in client.evaluate("document.querySelector('#framework-detail-body').innerText").lower()
    )
    client.evaluate(
        "document.querySelector('#framework-dialog').close(); document.querySelector('.fw-node[data-module=execution]').click(); document.querySelector('#framework-inspect').click()"
    )
    client.wait("document.querySelector('#framework-dialog').open")
    detail = client.evaluate("document.querySelector('#framework-detail-body').innerText")
    assert "Fold the cloth" in detail
    assert "No data provided for this call" in detail
    assert client.evaluate("document.querySelectorAll('#panels > .panel').length") == 2
    assert client.evaluate("document.querySelectorAll('#policy-events .event').length") == 1


def test_framework_live_detail_stays_selected_and_run_switch_rejects_late_metadata(browser):
    client, episode = browser
    set_method(episode, "EmbodiedEVO")
    episode.event(
        "runtime",
        "call.started",
        role="memory",
        operation_id="read",
        data={"operation": "memory.read", "input_ref": {"query": "saved grasp context"}},
    )
    workspace(client)
    client.wait(
        "document.querySelector('.fw-node[data-module=context]').classList.contains('active')"
    )
    client.evaluate(
        "document.querySelector('.fw-node[data-module=context]').click(); document.querySelector('#framework-inspect').click()"
    )
    client.wait("document.querySelector('#framework-dialog').open")
    selected = client.evaluate("document.querySelector('#framework-detail-title').textContent")
    episode.event(
        "runtime",
        "call.completed",
        role="memory",
        operation_id="read",
        data={
            "operation": "memory.read",
            "output_ref": {"text": "The original recorded memory result"},
        },
    )
    client.wait(
        "document.querySelector('#framework-detail-body').textContent.includes('The original recorded memory result')"
    )
    client.wait("document.querySelectorAll('.fw-node.active').length === 0")
    assert active(client) == []
    assert (
        client.evaluate("document.querySelector('#framework-detail-title').textContent") == selected
    )
    previous_max = int(client.evaluate("document.querySelector('#framework-seek').max"))
    episode.event("runtime", "context_window", data={"record": {"turn": 3, "retained_chunks": 2}})
    client.wait(f"Number(document.querySelector('#framework-seek').max) > {previous_max}")
    assert (
        client.evaluate("document.querySelector('#framework-detail-title').textContent") == selected
    )
    assert "The original recorded memory result" in client.evaluate(
        "document.querySelector('#framework-detail-body').innerText"
    )
    client.evaluate(
        "document.querySelector('#framework-dialog').close(); document.querySelector('#framework-play').click()"
    )
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "true"
    )
    other = ExperimentRecorder(episode.experiment.root.parent / "other", {"task": "empty"})
    other.episode()
    try:
        client.wait("!document.querySelector('#framework-refresh').disabled")
        client.evaluate(
            "window.originalFrameworkFetch=window.fetch; window.fetch=(url,options)=>String(url).startsWith('/api/capabilities?run=run') ? new Promise(resolve=>window.releaseFrameworkMetadata=()=>resolve(new Response(JSON.stringify({method:{label:'STALE METHOD'},roles:[]})))) : window.originalFrameworkFetch(url,options); document.querySelector('#framework-refresh').click()"
        )
        client.wait("typeof window.releaseFrameworkMetadata === 'function'")
        client.evaluate("selectRun('other')")
        assert not client.evaluate("document.querySelector('#framework-dialog').open")
        assert "saved grasp context" not in client.evaluate(
            "document.querySelector('#framework-io').textContent"
        )
        client.evaluate(
            "window.releaseFrameworkMetadata(); window.fetch=window.originalFrameworkFetch"
        )
        client.wait(
            "state.key === 'other' && state.cursor !== '' && !document.querySelector('#framework-refresh').disabled"
        )
        assert "STALE METHOD" not in client.evaluate(
            "document.querySelector('#framework').textContent"
        )
        assert (
            client.evaluate(
                "document.querySelector('#framework-play').getAttribute('aria-pressed')"
            )
            == "false"
        )
        assert (
            client.evaluate(
                "document.querySelector('#framework-follow').getAttribute('aria-pressed')"
            )
            == "false"
        )
        assert not client.evaluate(
            "document.querySelector('.fw-node[data-module=context]').classList.contains('active')"
        )
    finally:
        other.close()


def test_framework_timeline_replaces_redundant_record_chooser_and_navigates_saved_results(browser):
    client, episode = browser
    episode.event(
        "runtime",
        "call.started",
        role="memory",
        operation_id="read",
        data={
            "operation": "memory.read",
            "input_ref": {"query": "saved context"},
        },
    )
    workspace(client)
    assert not client.evaluate(
        "document.querySelector('#framework-call, #framework-count, #framework-latest, #framework-selected-note')"
    )
    assert "saved context" in client.evaluate("document.querySelector('#framework-io').innerText")
    episode.event(
        "runtime",
        "call.completed",
        role="memory",
        operation_id="read",
        data={
            "operation": "memory.read",
            "output_ref": {"text": "Updated saved memory result"},
        },
    )
    client.wait(
        "document.querySelector('#framework-io').textContent.includes('Updated saved memory result')"
    )
    memory_end = int(client.evaluate("document.querySelector('#framework-seek').max"))
    record_call(episode, "benchmark", "get_score", "score", {}, {"score": 10}, "evaluator")
    client.wait(f"Number(document.querySelector('#framework-seek').max) > {memory_end}")
    previous_max = int(client.evaluate("document.querySelector('#framework-seek').max"))

    episode.event("runtime", "context_window", data={"record": {"retained_chunks": 17}})
    client.wait(f"Number(document.querySelector('#framework-seek').max) > {previous_max}")
    seek(client, "document.querySelector('#framework-seek').max")
    assert "Retained chunks: 17" in io_sections(client)["Output"]["text"]
    seek(client, memory_end)
    assert "Updated saved memory result" in client.evaluate(
        "document.querySelector('#framework-io').textContent"
    )
    client.evaluate("document.querySelector('#framework-previous').click()")
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#framework-io').textContent"
    )
    assert "Updated saved memory result" not in client.evaluate(
        "document.querySelector('#framework-io').textContent"
    )


def test_framework_configuration_only_gray_and_observation_is_execution_stage(browser):
    client, episode = browser
    set_method(episode, "EmbodiedEVO")
    workspace(client)
    client.wait("document.querySelector('#framework-method').textContent === 'EmbodiedEVO'")
    assert not client.evaluate(
        "document.querySelector('.fw-node[data-module=learning]').classList.contains('active')"
    )
    client.evaluate("document.querySelector('.fw-node[data-module=learning]').click()")
    assert "No input or output is available yet" in client.evaluate(
        "document.querySelector('#framework-io').textContent"
    )
    assert client.evaluate("document.querySelector('#framework-inspect').disabled")
    record_call(
        episode,
        "benchmark",
        "observe",
        "camera",
        {},
        {
            "instruction": "A saved observation",
            "step": 0,
            "max_episode_steps": 60,
            "images": {
                "cam_head": {"artifact_ref": "head.jpg"},
                "cam_left_wrist": {"artifact_ref": "left.jpg"},
            },
            "state": {"left_arm_joint_state": [0, 0.2, -0.3], "right_ee_joint_state": [1]},
        },
        "environment",
    )
    client.wait("document.querySelector('#framework-step-title').textContent.includes('observe')")
    seek(client, "document.querySelector('#framework-seek').max")
    assert active(client) == ["execution"]
    assert "Acquire observation" in client.evaluate(
        "document.querySelector('.fw-io-stage').textContent"
    )
    client.evaluate("document.querySelector('.fw-node[data-module=execution]').click()")
    assert "A saved observation" in client.evaluate(
        "document.querySelector('#framework-io').textContent"
    )
    observation = io_sections(client)["Output"]
    assert observation["text"] == "A saved observation"
    assert observation["context"] == "Step 0 / 60 · 2 cameras · Robot state recorded"
    assert observation["boundary"] == "From: Environment"
    assert io_sections(client)["Input"]["boundary"] == "To: Environment"
    assert "0, 0.2, -0.3" not in client.evaluate(
        "document.querySelector('#framework-io').textContent"
    )
    assert not client.evaluate("document.querySelector('#framework-io .fw-io-field')")
    assert client.evaluate("document.querySelector('.fw-io-role').textContent") == "Environment"
    assert client.evaluate(
        "[...document.querySelectorAll('#framework-io .fw-io-block')].every(card=>!['auto','scroll'].includes(getComputedStyle(card).overflowY))"
    )
    assert client.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_framework_live_overlap_playback_and_completed_run(browser):
    client, episode = browser
    episode.event("runtime", "context_window", data={"record": {"turn": 1}})
    episode.event(
        "runtime",
        "call.started",
        role="memory",
        operation_id="read",
        data={"operation": "memory.read", "input_ref": {"query": "context query"}},
    )
    episode.event(
        "policy",
        "call.started",
        role="policy",
        operation_id="predict",
        data={"operation": "predict_actions", "input_ref": {"instruction": "act now"}},
    )
    workspace(client)
    client.wait("document.querySelectorAll('.fw-node.active').length === 2")
    assert active(client) == ["execution", "context"]
    assert "act now" in client.evaluate("document.querySelector('#framework-io').innerText")
    episode.event(
        "policy",
        "call.completed",
        role="policy",
        operation_id="predict",
        data={"operation": "predict_actions", "output_ref": {"action": "move"}},
    )
    client.wait("document.querySelectorAll('.fw-node.active').length === 1")
    assert active(client) == ["context"]
    assert "context query" in client.evaluate("document.querySelector('#framework-io').innerText")
    episode.finish("benchmark_terminal", verdict={"success": True})
    episode.experiment.finish("benchmark_terminal")
    client.wait(
        "document.querySelector('#framework-position').textContent.includes('Run finished')"
    )
    assert active(client) == ["execution"]
    assert "Latest recorded step" in client.evaluate(
        "document.querySelector('#framework-selected-state').textContent"
    )
    seek(client, "document.querySelector('#framework-seek').max - 3")
    assert active(client) == ["context"]
    client.evaluate("document.querySelector('#framework-play').click()")
    client.wait(
        "document.querySelector('#framework-step-title').textContent.includes('Read archived memory')"
    )
    assert active(client) == ["context"]
    client.wait(
        "document.querySelector('#framework-step-title').textContent.includes('predict actions')"
    )
    assert active(client) == ["execution"]
    client.evaluate("document.querySelector('#framework-follow').click()")
    assert active(client) == ["execution"]
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "false"
    )


def test_finished_run_lights_latest_step_when_following_latest(browser):
    client, episode = browser
    record_call(
        episode,
        "policy",
        "predict_actions",
        "prediction",
        {"instruction": "Fold the cloth"},
        {"action": "fold"},
        "policy",
    )
    episode.finish("benchmark_terminal")
    episode.experiment.finish("benchmark_terminal")
    workspace(client)
    assert active(client) == ["execution"]
    assert "Run finished · Latest recorded step" in client.evaluate(
        "document.querySelector('#framework-position').textContent"
    )
    assert io_sections(client)["Output"]["text"] == "Action: fold"
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "false"
    )
    assert client.evaluate(
        "document.querySelector('#framework-seek').value === document.querySelector('#framework-seek').max"
    )


def test_interrupted_last_start_is_highlighted_as_history_not_running(browser):
    client, episode = browser
    episode.event(
        "runtime",
        "call.started",
        role="memory",
        operation_id="read",
        data={"operation": "memory.read", "input_ref": {"query": "unfinished query"}},
    )
    episode.finish("interrupted")
    episode.experiment.finish("interrupted")
    workspace(client)
    assert active(client) == ["context"]
    assert "Latest recorded step" in client.evaluate(
        "document.querySelector('#framework-selected-state').textContent"
    )
    body = client.evaluate("document.querySelector('#framework-io').innerText")
    assert "Completion not recorded" in body and "Running" not in body
    client.evaluate("document.querySelector('#framework-inspect').click()")
    detail = client.evaluate("document.querySelector('#framework-detail-body').innerText")
    assert "Completion not recorded" in detail and "Running" not in detail


def test_roboicl_gpt_decision_then_simulator_execution_keep_distinct_stages(browser):
    client, episode = browser
    set_method(episode, "RoboICL")
    request = {
        "tools": [{"type": "function", "name": "act"}],
        "tool_choice": {"type": "function", "name": "act"},
        "input": [
            {"role": "system", "content": "Use the saved robot action contract."},
            {"role": "user", "content": "Fold the cloth"},
            {"role": "tool", "content": "The previous motion completed."},
        ],
    }
    episode.event(
        "llm",
        "call.started",
        role="planner",
        operation_id="action-gpt",
        data={"operation": "generate", "input_ref": request},
    )
    workspace(client)
    client.wait(
        "document.querySelector('.fw-node[data-module=execution]').classList.contains('active')"
    )
    assert active(client) == ["execution"]
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#framework-io').innerText"
    )
    assert list(io_sections(client)) == ["Input", "Output"]
    assert io_sections(client)["Input"]["boundary"] == "To: Planner"
    assert io_sections(client)["Output"]["boundary"] == "From: Planner"
    assert client.evaluate("document.querySelector('.fw-io-role').textContent") == "Planner"
    episode.event(
        "llm",
        "call.completed",
        role="planner",
        operation_id="action-gpt",
        data={
            "operation": "generate",
            "output_ref": {
                "output": [
                    {"role": "assistant", "content": "I will propose a folding action."},
                    {
                        "type": "function_call",
                        "name": "act",
                        "call_id": "act-one",
                        "arguments": '{"actions":[[0.1,0.2]]}',
                    },
                ]
            },
        },
    )
    episode.event(
        "benchmark",
        "call.started",
        role="environment",
        operation_id="robot",
        data={"operation": "execute", "input_ref": {"action": [0.1, 0.2]}},
    )
    client.wait("document.querySelector('.fw-io-stage').textContent === 'Execute in environment'")
    assert active(client) == ["execution"]
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#framework-io').innerText"
    )
    seek(client, "document.querySelector('#framework-seek').max - 1")
    assert io_sections(client)["Output"]["text"] == "1 proposed action · act"
    assert (
        io_sections(client)["Output"]["context"]
        == "Model proposal; execution is recorded separately"
    )
    assert io_sections(client)["Output"]["boundary"] == "From: Planner"
    assert client.evaluate("document.querySelector('.fw-io-role').textContent") == "Planner"
    client.evaluate("document.querySelector('#framework-inspect').click()")
    detail = client.evaluate("document.querySelector('#framework-detail-body').innerText")
    assert "act" in detail and "0.1" in detail
    assert "simulator execution" in detail.lower()
    assert "Environment call" not in detail
    labels = client.evaluate(
        "[...document.querySelectorAll('#framework-detail-body .message-label')].map(x=>x.textContent)"
    )
    assert {"System instructions", "User", "Tool feedback", "Model"}.issubset(labels)
    assert "The previous motion completed." in detail
    assert "I will propose a folding action." in detail
    client.evaluate("document.querySelector('#framework-dialog').close()")
    seek(client, "document.querySelector('#framework-seek').max - 2")
    client.evaluate(
        "document.querySelector('.fw-node[data-module=execution]').click(); document.querySelector('#framework-inspect').click()"
    )
    pending = client.evaluate("document.querySelector('#framework-detail-body').innerText")
    assert "Awaiting response" in pending
    assert "I will propose a folding action." not in pending
    assert "Awaiting response" in io_sections(client)["Output"]["text"]
    assert "1 proposed action" not in client.evaluate(
        "document.querySelector('#framework-io').innerText"
    )
    assert io_sections(client)["Output"]["context"] == ""
    client.evaluate(
        "document.querySelector('#framework-dialog').close(); document.querySelector('#framework-follow').click()"
    )
    episode.event(
        "benchmark",
        "call.completed",
        role="environment",
        operation_id="robot",
        data={"operation": "execute", "output_ref": {"executed_steps": 1}},
    )
    episode.event(
        "runtime",
        "tool_results",
        data={
            "record": {"call_id": "act-one", "executed_steps": 1, "executed_step_interval": [0, 1]}
        },
    )
    episode.event(
        "benchmark", "result.received", data={"native_result": {"success": False, "score": 20}}
    )
    episode.finish("benchmark_terminal")
    episode.experiment.finish("benchmark_terminal")
    client.wait(
        "document.querySelector('#framework-step-title').textContent.includes('Read benchmark result')"
    )
    assert active(client) == ["evaluation"]
    assert client.evaluate("document.querySelectorAll('#policy-events .event').length") == 0
    assert "Model-generated actions appear in LLM and Execution" in client.evaluate(
        "document.querySelector('#policy-events').innerText"
    )
    seek(client, "document.querySelector('#framework-seek').max - 1")
    assert active(client) == ["execution"]
    assert "1 executed step" in client.evaluate("document.querySelector('#framework-io').innerText")
    assert list(io_sections(client)) == ["Input", "Output"]
    assert io_sections(client)["Input"]["boundary"] == "To: Not recorded"
    assert (
        io_sections(client)["Input"]["text"]
        == "No action request was saved with this execution receipt."
    )
    assert io_sections(client)["Output"]["boundary"] == "From: Environment"
    assert "Not recorded" not in io_sections(client)["Output"]["text"]
    client.evaluate("document.querySelector('#framework-inspect').click()")
    feedback = client.evaluate("document.querySelector('#framework-detail-body').innerText")
    assert "Execution feedback only" in feedback
    assert "To: Not recorded" in feedback
    assert "From: Environment" in feedback
    assert "Fold the cloth" not in feedback
    assert "I will propose a folding action." not in feedback


def test_framework_navigates_every_event_with_five_nodes_and_no_folded_execution(browser):
    client, episode = browser
    set_method(episode, "RoboICL")
    episode.event(
        "runtime",
        "call.started",
        role="policy",
        operation_id="get",
        data={"operation": "get_action", "input_ref": {}},
    )
    episode.event("runtime", "context_window", data={"record": {"turn": 3, "retained_chunks": 2}})
    record_call(
        episode,
        "llm",
        "generate",
        "model",
        {"tool_choice": {"name": "act"}},
        {
            "output": [
                {"type": "function_call", "name": "act", "arguments": '{"actions":[[0.1,0.2]]}'}
            ]
        },
        "planner",
    )
    episode.event(
        "runtime",
        "decisions",
        data={"record": {"requested_tensor": [[0.1, 0.2]], "dispatched_steps": 1}},
    )
    episode.event(
        "runtime",
        "call.completed",
        role="policy",
        operation_id="get",
        data={"operation": "get_action", "output_ref": {"actions": [[0.1, 0.2]]}},
    )
    for index in range(3):
        record_call(
            episode,
            "benchmark",
            "execute",
            f"execute-{index}",
            {"action": [0.1, 0.2]},
            {"executed_steps": 1},
            "environment",
        )
        record_call(
            episode, "benchmark", "observe", f"observe-{index}", {}, {"step": index}, "environment"
        )
        record_call(
            episode, "runtime", "update_obs", f"update-{index}", {"step": index}, None, "policy"
        )
        record_call(episode, "benchmark", "episode_done", f"done-{index}", {}, False, "environment")
    episode.event("benchmark", "result.received", data={"native_result": {"success": False}})
    episode.finish("benchmark_terminal")
    episode.experiment.finish("benchmark_terminal")
    workspace(client)
    assert not client.evaluate("document.querySelector('#framework-flow')")
    assert "Decision 3" in client.evaluate(
        "document.querySelector('#framework-position').textContent"
    )
    assert client.evaluate("document.querySelectorAll('.fw-node').length") == 5
    assert client.evaluate("document.querySelectorAll('.fw-node.active').length") == 1
    assert client.evaluate(
        "[...document.querySelectorAll('.fw-node-title')].map(x=>x.textContent)"
    ) == ["Agent", "Execution", "Evaluation", "Context", "Learning"]
    assert not client.evaluate(
        "document.querySelector('.fw-node-stages,.fw-node-status,.fw-node-evidence')"
    )
    assert not client.evaluate(
        "document.querySelector('.fw-node[data-module=learning]').matches('.active,.visited')"
    )
    assert "events" in client.evaluate("document.querySelector('#framework-position').textContent")
    assert "stages" not in client.evaluate(
        "document.querySelector('#framework-position').textContent"
    )
    client.evaluate(
        "document.querySelector('#framework-play').click(); document.querySelector('#framework-play').click()"
    )
    assert active(client) == ["orchestration"]
    assert "Initialize workflow" in client.evaluate(
        "document.querySelector('#framework-io').innerText"
    )
    client.evaluate("document.querySelector('#framework-next').click()")
    assert active(client) == ["orchestration"]
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#framework-io').innerText"
    )
    client.evaluate("document.querySelector('#framework-next').click()")
    assert active(client) == ["context"]
    assert "Retained chunks: 2" in io_sections(client)["Output"]["text"]
    client.evaluate("document.querySelector('#framework-next').click()")
    assert active(client) == ["execution"]
    assert "Awaiting response" in io_sections(client)["Output"]["text"]
    client.evaluate("document.querySelector('#framework-next').click()")
    assert io_sections(client)["Output"]["text"] == "1 proposed action · act"
    assert (
        io_sections(client)["Output"]["context"]
        == "Model proposal; execution is recorded separately"
    )
    assert (
        client.evaluate("document.querySelector('.fw-io-stage').textContent")
        == "Generate actions / code"
    )
    assert (
        client.evaluate("!!document.querySelector('.fw-links [data-flow=execution-environment]')")
        is False
    )
    # Repeated execute / observe / context-update / status calls retain both
    # their original boundaries instead of collapsing into a single loop.
    records = client.evaluate("""
      (()=>{
        const slider=document.querySelector('#framework-seek'), rows=[];
        for(let index=0;index<=Number(slider.max);index++){
          slider.value=index; slider.dispatchEvent(new Event('input'));
          rows.push({title:document.querySelector('#framework-step-title').textContent,
            position:document.querySelector('#framework-position').textContent,
            io:document.querySelector('#framework-io').innerText});
        }
        return rows;
      })()
    """)
    for title in [
        "Execute in environment",
        "Acquire observation",
        "Update observation history",
        "Check environment status",
    ]:
        selected = [row for row in records if title in row["title"]]
        assert len(selected) == 6, (title, selected)
        assert sum(row["title"].endswith("Started") for row in selected) == 3
        assert sum(row["title"].endswith("Returned") for row in selected) == 3
    assert all("events" in row["position"] and "Loop ×" not in row["position"] for row in records)
    assert any("false · Episode is still running" in row["io"] for row in records)
    assert active(client) == ["evaluation"]
    client.evaluate(
        "document.querySelector('#framework-follow').click(); document.querySelector('#framework-play').click()"
    )
    assert active(client) == ["orchestration"]
    client.wait(
        "document.querySelector('.fw-node[data-module=context]').classList.contains('active')"
    )
    client.evaluate("document.querySelector('#framework-play').click()")


def test_fast_environment_call_lights_on_arrival_and_saved_module_can_seek_its_step(browser):
    client, episode = browser
    workspace(client)
    record_call(episode, "benchmark", "observe", "fast-camera", {}, {"step": 7}, "environment")
    client.wait(
        "document.querySelector('#framework-selected-state').textContent === 'Just returned'"
    )
    assert active(client) == ["execution"]
    assert io_sections(client)["Output"]["text"] == "Control step: 7"
    client.wait(
        "!document.querySelector('.fw-node[data-module=execution]').classList.contains('active')"
    )
    assert (
        client.evaluate("document.querySelector('#framework-selected-state').textContent")
        == "Recorded · not current"
    )
    episode.event("benchmark", "result.received", data={"native_result": {"success": False}})
    episode.finish("benchmark_terminal")
    episode.experiment.finish("benchmark_terminal")
    client.wait(
        "document.querySelector('#framework-position').textContent.includes('Run finished')"
    )
    assert active(client) == ["evaluation"]
    client.evaluate("document.querySelector('.fw-node[data-module=execution]').click()")
    assert active(client) == ["evaluation"]
    client.evaluate("document.querySelector('#framework-go-to-step').click()")
    assert active(client) == ["execution"]
    assert (
        client.evaluate("document.querySelector('#framework-follow').getAttribute('aria-pressed')")
        == "false"
    )
    assert "Current step" in client.evaluate(
        "document.querySelector('#framework-selected-state').textContent"
    )
    assert io_sections(client)["Output"]["text"] == "Control step: 7"
