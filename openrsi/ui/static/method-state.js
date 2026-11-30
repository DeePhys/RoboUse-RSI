/* Read-only projection of persisted method state; textContent handles model text. */
function drawMethodState(value) {
  const root = document.getElementById('method-state');
  root.replaceChildren();
  root.hidden = !value?.emerge && !value?.code_session;
  if (root.hidden) return;
  const text = (tag, content, className = '') => {
    const el = document.createElement(tag);
    el.textContent = content;
    el.className = className;
    return el;
  };
  if (value.emerge) {
    const plan = value.emerge;
    const labels = {
      active: 'Current step',
      pending: 'Pending',
      completed: 'Verified complete',
      failed: 'Incomplete',
      abandoned: 'Abandoned'
    };
    root.append(text('h2', 'Task plan & local recovery'));
    root.append(text('p', `PLAN.md · ${plan.mode === 'execution' ? 'Execution mode' : 'Planning mode'} · Revision ${plan.revision}`, 'muted'));
    const list = document.createElement('ol');
    for (const step of plan.steps || []) {
      const item = text('li', '', step.status === 'active' ? 'current-plan-step' : '');
      item.append(text('strong', `${labels[step.status] || step.status} · ${step.target_change}`));
      item.append(text('p', `Objects: ${(step.objects || []).join(', ')}`));
      item.append(text('p', `Preconditions: ${(step.preconditions || []).join('; ') || 'Not specified'}`));
      item.append(text('p', `Completion criteria: ${(step.criteria || []).join('; ')}`));
      if (step.evidence) item.append(text('p', `Evidence: ${step.evidence}`));
      list.append(item);
    }
    root.append(list);
    const stack = plan.recovery_stack || [];
    root.append(text('h3', `Recovery stack · ${stack.length}`));
    for (const goal of [...stack].reverse()) root.append(text('p', `${goal.target_change} · Return to ${goal.parent}`));
    if (!stack.length) root.append(text('p', 'No active recovery branches', 'muted'));
    if (plan.last_check) root.append(text('p', `Latest check: ${plan.last_check.stage} · ${plan.last_check.result.verdict} · ${plan.last_check.result.reason}`));
  }
  if (value.code_session) {
    const budget = value.code_session.budget;
    root.append(text('h2', 'Code session budget'));
    root.append(text('p', `${budget.executions_used} executions used · ${budget.executions_remaining} remaining · ${budget.native_steps_remaining} scene steps left · ${budget.total_executed_steps} total steps · ${budget.resets} resets`));
    root.append(text('p', `Latest feedback: ${budget.elapsed_seconds.toFixed(1)}s elapsed · ${budget.seconds_remaining.toFixed(1)}s exploration time remaining · ${budget.reset_available ? 'Scene reset available' : 'Reset unavailable in this session'}`, 'muted'));
  }
}
