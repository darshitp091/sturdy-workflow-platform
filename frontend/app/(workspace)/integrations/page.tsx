const integrations = [
  ["Google Sheets", "Trigger from new rows and read or update sheets."],
  ["Slack", "Send messages to channels and teammates."],
  ["Notion", "Create and update pages and database items."],
  ["Airtable", "Work with records in Airtable bases."],
  ["HTTP request", "Call an API with a configured endpoint."],
  ["AI prompt", "Use a model to transform workflow data."],
];

export default function IntegrationsPage() {
  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Connected services</p><h1>Integrations</h1><p>Browse the services planned for the native node catalog.</p></div></section>
    <div className="inline-alert" role="status"><strong>Connections are not live yet.</strong><span>Nango and provider credential setup will be connected before integrations can be authorized. No secret is collected on this page.</span></div>
    <section className="integration-grid" aria-label="Integration catalog">{integrations.map(([name, description]) => <article className="integration-card" key={name}><span className="integration-card-icon" aria-hidden="true">◇</span><strong>{name}</strong><p>{description}</p></article>)}</section>
  </div>;
}