import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, ChevronLeft, ChevronRight, Download, RefreshCw, ShieldCheck } from "lucide-react";
import { AdminOverview, api } from "./api";

type Props = { onBack: () => void };

export default function AdminPanel({ onBack }: Props) {
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [userId, setUserId] = useState("");
  const [clientId, setClientId] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [approvingUserId, setApprovingUserId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    api.adminOverview({ user_id: userId, client_id: clientId, page, page_size: 25 })
      .then((result) => {
        if (active) setOverview(result);
      })
      .catch((cause: Error) => {
        if (active) setError(cause.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [userId, clientId, page, refreshKey]);

  const availableClients = useMemo(
    () => overview?.clients.filter((client) => !userId || client.user_id === userId) ?? [],
    [overview, userId],
  );
  const pageCount = overview ? Math.max(1, Math.ceil(overview.total_reports / overview.page_size)) : 1;

  async function exportCsv() {
    setExporting(true);
    setError("");
    try {
      const file = await api.exportAdminReports({ user_id: userId, client_id: clientId });
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = "relatorios-verde.csv";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setExporting(false);
    }
  }

  async function approveUser(targetUserId: string) {
    setApprovingUserId(targetUserId);
    setError("");
    try {
      await api.approveAdminUser(targetUserId);
      setRefreshKey((key) => key + 1);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setApprovingUserId(null);
    }
  }

  return (
    <section className="admin-page">
      <button className="back-button" onClick={onBack}><ArrowLeft size={17} /> Voltar aos relatórios</button>
      <div className="admin-heading">
        <div>
          <p className="eyebrow">ACESSO RESTRITO</p>
          <h1><ShieldCheck size={27} /> Painel administrativo</h1>
          <p className="muted">Consulta de cadastros e relatórios. Fotos e PDFs não são exibidos.</p>
        </div>
        <button className="button secondary" onClick={() => setRefreshKey((key) => key + 1)} aria-label="Atualizar painel">
          <RefreshCw size={17} /> Atualizar
        </button>
      </div>

      {error && <div role="alert" className="admin-error">{error}</div>}
      {overview && <>
        <div className="admin-stats">
          <article><span>Prestadores</span><strong>{overview.stats.users}</strong></article>
          <article><span>Aguardando autorização</span><strong>{overview.stats.pending_users}</strong></article>
          <article><span>Clientes</span><strong>{overview.stats.clients}</strong></article>
          <article><span>Relatórios</span><strong>{overview.stats.reports}</strong></article>
          <article><span>Concluídos</span><strong>{overview.stats.completed}</strong></article>
          <article><span>Rascunhos</span><strong>{overview.stats.drafts}</strong></article>
        </div>

        <div className="admin-filters">
          <label>Prestador
            <select value={userId} onChange={(event) => {
              setUserId(event.target.value);
              setClientId("");
              setPage(1);
            }}>
              <option value="">Todos os prestadores</option>
              {overview.users.map((user) => <option key={user.id} value={user.id}>{user.email}</option>)}
            </select>
          </label>
          <label>Cliente
            <select value={clientId} onChange={(event) => {
              setClientId(event.target.value);
              setPage(1);
            }}>
              <option value="">Todos os clientes</option>
              {availableClients.map((client) => <option key={client.id} value={client.id}>{client.name} · {client.user_email}</option>)}
            </select>
          </label>
          <button className="button secondary" type="button" onClick={exportCsv} disabled={exporting}>
            <Download size={17} /> {exporting ? "Exportando..." : "Exportar CSV"}
          </button>
        </div>

        <section className="admin-section">
          <div className="admin-section-heading"><div><h2>Relatórios por prestador ou cliente</h2><p className="muted">{overview.total_reports} resultado(s)</p></div></div>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>Prestador</th><th>Cliente</th><th>Serviço</th><th>Status</th><th>Data</th><th>Fotos</th></tr></thead>
              <tbody>
                {overview.reports.map((report) => <tr key={report.id}>
                  <td data-label="Prestador">{report.user_email}</td>
                  <td data-label="Cliente"><span>{report.client_name}<small>{report.client_phone || "Sem telefone"}</small></span></td>
                  <td data-label="Serviço"><span><strong>{report.title}</strong><small>{report.description || "Sem descrição"}</small></span></td>
                  <td data-label="Status"><span className={`status ${report.status}`}>{report.status === "draft" ? "Rascunho" : "Concluído"}</span></td>
                  <td data-label="Data">{new Date(report.created_at).toLocaleDateString("pt-BR")}</td>
                  <td data-label="Fotos">{report.photo_count}</td>
                </tr>)}
                {!loading && overview.reports.length === 0 && <tr><td className="admin-empty" colSpan={6}>Nenhum relatório encontrado para os filtros selecionados.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="admin-pagination">
            <span>Página {page} de {pageCount}</span>
            <div>
              <button className="icon-button" disabled={page <= 1 || loading} onClick={() => setPage((current) => current - 1)} aria-label="Página anterior"><ChevronLeft size={18} /></button>
              <button className="icon-button" disabled={page >= pageCount || loading} onClick={() => setPage((current) => current + 1)} aria-label="Próxima página"><ChevronRight size={18} /></button>
            </div>
          </div>
        </section>

        <section className="admin-section">
          <div className="admin-section-heading"><div><h2>Clientes cadastrados</h2><p className="muted">Dados de contato e prestador responsável.</p></div></div>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>Cliente</th><th>Telefone</th><th>Prestador</th><th>Relatórios</th></tr></thead>
              <tbody>
                {overview.clients.filter((client) => !userId || client.user_id === userId).map((client) => <tr key={client.id}>
                  <td data-label="Cliente">{client.name}</td><td data-label="Telefone">{client.phone || "—"}</td><td data-label="Prestador">{client.user_email}</td><td data-label="Relatórios">{client.report_count}</td>
                </tr>)}
                {overview.clients.filter((client) => !userId || client.user_id === userId).length === 0 && <tr><td className="admin-empty" colSpan={4}>Nenhum cliente cadastrado.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>

        <section className="admin-section">
          <div className="admin-section-heading"><div><h2>Contas e autorizações</h2><p className="muted">Novas contas precisam ser autorizadas antes do primeiro acesso.</p></div></div>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>E-mail</th><th>Clientes</th><th>Relatórios</th><th>Acesso</th><th>Ação</th></tr></thead>
              <tbody>
                {overview.users.filter((user) => !userId || user.id === userId).map((user) => <tr key={user.id}>
                  <td data-label="E-mail">{user.email}</td>
                  <td data-label="Clientes">{user.client_count}</td>
                  <td data-label="Relatórios">{user.report_count}</td>
                  <td data-label="Acesso"><span className={`status ${user.is_approved ? "completed" : "draft"}`}>{user.is_approved ? "Autorizada" : "Pendente"}</span></td>
                  <td data-label="Ação">{user.is_approved ? "—" : <button className="button secondary admin-approve" disabled={approvingUserId === user.id} onClick={() => approveUser(user.id)}><Check size={15} />{approvingUserId === user.id ? "Autorizando..." : "Autorizar"}</button>}</td>
                </tr>)}
              </tbody>
            </table>
          </div>
        </section>
      </>}
      {loading && <p className="admin-loading">Carregando dados administrativos...</p>}
    </section>
  );
}
