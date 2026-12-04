const callEvents = new Set(['call.started', 'call.completed', 'call.failed']);

const contextRecords = new Set(['context_window', 'image_budget',
  'head_calibration_context', 'train_reference_checks'
]);

const executionOperations = new Set(['python', 'python.execute', 'shell.command',
  'intervention.execute', 'execute', 'execute_plan', 'execute_motion', 'move_to',
  'set_gripper', 'stabilize', 'place_in_bin', 'pi0_pick', 'policy.run', 'segment',
  'back_project', 'view_env_state', 'execution_trace', 'action_schema', 'observe',
  'read_text_file', 'write_text_file', 'list_dir'
]);

export function classify(event) {
  const kind = event.event || '',
    data = event.data || {},
    op = data.operation || '';
  if (event.category === 'policy' || event.category === 'llm') return null;
  if (event.category === 'runtime' && contextRecords.has(kind)) return 'context';
  if (/^knowledge\.(write|freeze)$/.test(op)) return 'learning';
  if (/^(memory|context)\./.test(op) || op === 'knowledge.read') return 'context';
  if (op === 'agent.decide' || /^plan\./.test(op)) return 'orchestration';
  if (['screen', 'judge', 'verification', 'result', 'episode_done'].includes(op) ||
    /^(evaluation|verification|diagnosis)\./.test(op)) return 'evaluation';
  if (callEvents.has(kind)) {
    if (event.category === 'benchmark' && ['observe', 'get_observation'].includes(op)) return null;
    return op && (event.category === 'benchmark' || executionOperations.has(op) ||
      /^(robot|motion|robot_cells)\./.test(op)) ? 'execution' : null;
  }
  if (['reflection', 'publication', 'distillation.completed', 'experience.distilled',
      'knowledge.written', 'knowledge.published', 'knowledge.frozen', 'knowledge.revised',
      'knowledge.validated', 'plan.published', 'grounded_plan.created'
    ].includes(kind)) return 'learning';
  if (/^(memory|context)\./.test(kind) || kind === 'experience.snapshot' ||
    kind === 'knowledge.read') return 'context';
  if (['screen', 'judgment', 'verification', 'terminal_screen', 'verification_unavailable',
      'benchmark.scored', 'result.normalized', 'usage.reported'
    ].includes(kind) ||
    /^(verification|diagnosis|evaluation)\./.test(kind)) return 'evaluation';
  if (['policy_window', 'intervention.requested', 'repair_budget_exhausted', 'episode.started',
      'method.configured', 'method.profile', 'method.finished', 'method.failed',
      'capabilities.registered', 'emerge.updated', 'exploration.finished'
    ].includes(kind) ||
    /^plan\./.test(kind)) return 'orchestration';
  if (['code_policy.cell', 'code_policy.primitives', 'code_dialogue.tool', 'tool_results',
      'repair', 'control_step.executed'
    ].includes(kind) ||
    /^(motion|robot_cells)\./.test(kind)) return 'execution';
  return null;
}

export function dialogueRole(event) {
  // A service implementation is not a functional role: generic executor/VLA
  // calls remain exclusively in the existing LLM/Policy streams.
  const role = String(event.role || event.interaction?.role || '').toLowerCase();
  if (['screen', 'screener', 'judge', 'judgment', 'expert', 'verifier', 'verification',
      'evaluation'
    ].includes(role)) return 'evaluation';
  if (['planner', 'planning', 'operator', 'supervisor'].includes(role)) return 'orchestration';
  if (['memory', 'context', 'retriever'].includes(role)) return 'context';
  if (['reflection', 'reflector', 'distiller', 'learning'].includes(role)) return 'learning';
  return null;
}
