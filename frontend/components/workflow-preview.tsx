export function WorkflowPreview() {
  return (
    <div className="workflow-preview" role="group" aria-label="Example workflow and its execution trace">
      <div className="preview-topline"><span>Lead follow-up <span aria-hidden="true">/</span> v04</span><span className="preview-state"><i /> Ready to run</span></div>
      <div className="preview-body">
        <div className="preview-canvas">
          <div className="canvas-grid" aria-hidden="true" />
          <div className="preview-flow">
            <div className="preview-node node-trigger"><span className="node-glyph">↳</span><span><b>New lead arrives</b><small>Google Sheets · Trigger</small></span><i /></div>
            <div className="preview-wire" aria-hidden="true" />
            <div className="preview-node node-action"><span className="node-glyph">✦</span><span><b>Summarize the request</b><small>AI · Transform</small></span><i /></div>
            <div className="preview-wire" aria-hidden="true" />
            <div className="preview-node node-send"><span className="node-glyph">↗</span><span><b>Brief the sales team</b><small>Slack · Action</small></span><i /></div>
          </div>
        </div>
        <div className="preview-run">
          <div className="run-heading"><span>Latest run</span><span className="run-success"><i /> Completed</span></div>
          <ol className="preview-timeline">
            <li className="run-line"><span className="run-check">✓</span><span>Lead received</span><time>09:42:08</time></li>
            <li className="run-line"><span className="run-check">✓</span><span>Request summarized</span><time>09:42:09</time></li>
            <li className="run-line"><span className="run-check">✓</span><span>Team notified</span><time>09:42:10</time></li>
          </ol>
        </div>
      </div>
      <div className="preview-caption"><span>Execution trace</span><span>3 steps · 1.8 sec</span></div>
    </div>
  );
}