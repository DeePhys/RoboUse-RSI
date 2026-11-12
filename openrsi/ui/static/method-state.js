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
      active: '当前步骤',
      pending: '待执行',
      completed: '已验证完成',
      failed: '未完成',
      abandoned: '已放弃'
    };
    root.append(text('h2', '任务计划与局部恢复'));
    root.append(text('p', `PLAN.md · ${plan.mode === 'execution' ? '执行模式' : '规划模式'} · 修订 ${plan.revision}`, 'muted'));
    const list = document.createElement('ol');
    for (const step of plan.steps || []) {
      const item = text('li', '', step.status === 'active' ? 'current-plan-step' : '');
      item.append(text('strong', `${labels[step.status] || step.status} · ${step.target_change}`));
      item.append(text('p', `对象：${(step.objects || []).join('、')}`));
      item.append(text('p', `前提：${(step.preconditions || []).join('；') || '未声明'}`));
      item.append(text('p', `完成条件：${(step.criteria || []).join('；')}`));
      if (step.evidence) item.append(text('p', `验证证据：${step.evidence}`));
      list.append(item);
    }
    root.append(list);
    const stack = plan.recovery_stack || [];
    root.append(text('h3', `恢复栈 · ${stack.length}`));
    for (const goal of [...stack].reverse()) root.append(text('p', `${goal.target_change} · 返回 ${goal.parent}`));
    if (!stack.length) root.append(text('p', '当前没有局部补救分支', 'muted'));
    if (plan.last_check) root.append(text('p', `最近检查：${plan.last_check.stage} · ${plan.last_check.result.verdict} · ${plan.last_check.result.reason}`));
  }
  if (value.code_session) {
    const budget = value.code_session.budget;
    root.append(text('h2', '持久代码会话额度'));
    root.append(text('p', `已提交 ${budget.executions_used} 次，剩余 ${budget.executions_remaining} 次 · 本场景动作剩余 ${budget.native_steps_remaining} 步 · 累计动作 ${budget.total_executed_steps} 步 · reset ${budget.resets} 次`));
    root.append(text('p', `最近反馈：累计 ${budget.elapsed_seconds.toFixed(1)} 秒，探索时间剩余 ${budget.seconds_remaining.toFixed(1)} 秒 · ${budget.reset_available ? '允许同场景 reset' : '本会话不可 reset'}`, 'muted'));
  }
}
