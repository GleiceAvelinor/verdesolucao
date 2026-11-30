import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Check, FileText, LayoutDashboard, Leaf, LogOut, Pencil, Plus, X } from "lucide-react";
import { api, Client, getToken, Report } from "./api";
import AdminPanel from "./AdminPanel";

type Screen = "auth" | "list" | "new" | "detail" | "admin";
type PhotoSelection = { pair_index: number; before?: File; after?: File };
type PhotoStage = "before" | "after";

const captionKey = (pairIndex: number, stage: PhotoStage) => `${pairIndex}:${stage}`;
const captionsFor = (report: Report) =>
  Object.fromEntries(
    report.pairs.flatMap((pair) => [
      ...(pair.before ? [[captionKey(pair.pair_index, "before"), pair.before.caption ?? ""]] : []),
      ...(pair.after ? [[captionKey(pair.pair_index, "after"), pair.after.caption ?? ""]] : []),
    ]),
  );

export default function App() {
  const resetTokenFromUrl = new URLSearchParams(window.location.search).get("reset_token") ?? "";
  const [screen, setScreen] = useState<Screen>(getToken() && !resetTokenFromUrl ? "list" : "auth");
  const [authMode, setAuthMode] = useState<"login" | "register" | "forgot" | "reset">(resetTokenFromUrl ? "reset" : "login");
  const [resetToken, setResetToken] = useState(resetTokenFromUrl);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [clients, setClients] = useState<Client[]>([]);
  const [isAdmin, setIsAdmin] = useState(false);
  const [reports, setReports] = useState<Report[]>([]);
  const [selected, setSelected] = useState<Report | null>(null);
  const [photoUrls, setPhotoUrls] = useState<Record<string, string>>({});
  const [clientId, setClientId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [locationLabel, setLocationLabel] = useState("");
  const [newClientName, setNewClientName] = useState("");
  const [newClientPhone, setNewClientPhone] = useState("");
  const [photos, setPhotos] = useState<PhotoSelection[]>([]);
  const [photoCaptions, setPhotoCaptions] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadDashboard() {
    const [clientData, reportData, currentUser] = await Promise.all([
      api.clients(),
      api.reports(),
      api.currentUser(),
    ]);
    setClients(clientData);
    setReports(reportData);
    setIsAdmin(currentUser.is_admin);
  }

  function openAdmin() {
    setError("");
    setScreen("admin");
  }

  function startNewReport() {
    setClientId("");
    setTitle("");
    setDescription("");
    setLocationLabel("");
    setSelected(null);
    setPhotos([]);
    setPhotoCaptions({});
    setError("");
    setScreen("new");
  }

  useEffect(() => {
    if (getToken()) loadDashboard().catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!selected) {
      setPhotoUrls({});
      return;
    }
    let active = true;
    let activeUrls: string[] = [];
    setPhotoUrls({});
    const photoIds = [
      ...new Set(
        selected.pairs
          .flatMap((pair) => [pair.before?.id, pair.after?.id])
          .filter((id): id is string => Boolean(id)),
      ),
    ];
    Promise.allSettled(photoIds.map(async (id) => [id, URL.createObjectURL(await api.photo(selected.id, id))] as const))
      .then((results) => {
        const entries = results.filter(
          (result): result is PromiseFulfilledResult<readonly [string, string]> => result.status === "fulfilled",
        );
        if (entries.length !== results.length) {
          entries.forEach(({ value: [, url] }) => URL.revokeObjectURL(url));
          const failure = results.find((result): result is PromiseRejectedResult => result.status === "rejected");
          if (active && failure) setError((failure.reason as Error).message);
          return;
        }
        const values = entries.map(({ value }) => value);
        if (active) {
          const urls = Object.fromEntries(values);
          activeUrls = Object.values(urls);
          setPhotoUrls(urls);
        }
        else values.forEach(([, url]) => URL.revokeObjectURL(url));
      })
      .catch((e: Error) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
      activeUrls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [selected]);

  async function submitAuth(event: FormEvent) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (authMode === "forgot") {
        const result = await api.forgot(email);
        setNotice(result.message);
      } else if (authMode === "reset") {
        const result = await api.reset(resetToken, password);
        setNotice(result.message);
        setPassword("");
        setResetToken("");
        window.history.replaceState({}, "", window.location.pathname);
        setAuthMode("login");
      } else if (authMode === "register") {
        const result = await api.register(email, password);
        setNotice(result.message);
        setPassword("");
        setAuthMode("login");
      } else {
        await api.login(email, password);
        await loadDashboard();
        setScreen("list");
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function addClient() {
    if (!newClientName.trim()) return;
    try {
      const client = await api.createClient(newClientName, newClientPhone);
      setClients((items) => [...items, client]);
      setClientId(client.id);
      setNewClientName("");
      setNewClientPhone("");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function createReport(event: FormEvent) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (!clientId) throw new Error("Selecione ou cadastre um cliente.");
      const report = await api.createReport(clientId, title, description, locationLabel);
      setSelected(report);
      setPhotos([]);
      setPhotoCaptions(captionsFor(report));
      setLocationLabel(report.location_label ?? "");
      await loadDashboard();
      setScreen("detail");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function choosePhoto(pair_index: number, stage: "before" | "after", event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setPhotos((items) => {
      const current = items.find((item) => item.pair_index === pair_index);
      if (current) return items.map((item) => item.pair_index === pair_index ? { ...item, [stage]: file } : item);
      return [...items, { pair_index, [stage]: file }];
    });
    event.target.value = "";
  }

  async function uploadAndRefresh() {
    if (!selected) return;
    setLoading(true);
    setError("");
    try {
      await persistReportDetails();
      for (const pair of photos) {
        if (pair.before) {
          await api.upload(
            selected.id,
            pair.pair_index,
            "before",
            pair.before,
            photoCaptions[captionKey(pair.pair_index, "before")] ?? "",
            Boolean(selected.pairs.find((saved) => saved.pair_index === pair.pair_index)?.before),
          );
          setPhotos((items) => items.map((item) => item.pair_index === pair.pair_index ? { ...item, before: undefined } : item));
        }
        if (pair.after) {
          await api.upload(
            selected.id,
            pair.pair_index,
            "after",
            pair.after,
            photoCaptions[captionKey(pair.pair_index, "after")] ?? "",
            Boolean(selected.pairs.find((saved) => saved.pair_index === pair.pair_index)?.after),
          );
          setPhotos((items) => items.map((item) => item.pair_index === pair.pair_index ? { ...item, after: undefined } : item));
        }
      }
      const fresh = await api.report(selected.id);
      setSelected(fresh);
      setTitle(fresh.title);
      setDescription(fresh.description);
      setLocationLabel(fresh.location_label ?? "");
      setPhotoCaptions(captionsFor(fresh));
      setPhotos([]);
      setNotice("Fotos salvas no relatório.");
      await loadDashboard();
    } catch (e) {
      setError((e as Error).message);
      try {
        setSelected(await api.report(selected.id));
      } catch {
        // Keep the original upload error visible if refreshing also fails.
      }
    } finally {
      setLoading(false);
    }
  }

  async function persistReportDetails() {
    if (!selected || selected.status !== "draft") return;
    const savedPhotos = selected.pairs.flatMap((pair) => [
      ...(pair.before
        ? [{
            id: pair.before.id,
            caption: photoCaptions[captionKey(pair.pair_index, "before")]?.trim() || null,
          }]
        : []),
      ...(pair.after
        ? [{
            id: pair.after.id,
            caption: photoCaptions[captionKey(pair.pair_index, "after")]?.trim() || null,
          }]
        : []),
    ]);
    const updated = await api.updateReport(
      selected.id,
      title,
      description,
      locationLabel,
      savedPhotos,
    );
    setSelected(updated);
    setTitle(updated.title);
    setDescription(updated.description);
    setLocationLabel(updated.location_label ?? "");
    setPhotoCaptions(captionsFor(updated));
    return updated;
  }

  async function saveReportDetails() {
    if (!selected) return;
    setLoading(true);
    setError("");
    try {
      await persistReportDetails();
      setNotice("Alterações salvas.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function downloadPdf() {
    if (!selected) return;
    setLoading(true);
    setError("");
    try {
      await persistReportDetails();
      const blob = await api.pdf(selected.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `relatorio-${selected.id}.pdf`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      const fresh = await api.report(selected.id);
      setSelected(fresh);
      setTitle(fresh.title);
      setDescription(fresh.description);
      setLocationLabel(fresh.location_label ?? "");
      setPhotoCaptions(captionsFor(fresh));
      await loadDashboard();
      setNotice("PDF gerado e baixado.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function sharePdf() {
    if (!selected) return;
    const whatsappUrl = `https://wa.me/?text=${encodeURIComponent(`Olá! Segue o relatório do serviço: ${selected.title}.`)}`;
    const shareWindow = window.open("", "_blank");
    setLoading(true);
    setError("");
    try {
      await persistReportDetails();
      const blob = await api.pdf(selected.id);
      const file = new File([blob], `relatorio-${selected.id}.pdf`, { type: "application/pdf" });
      let nativeShareCompleted = false;
      let nativeShareCancelled = false;
      if (
        navigator.userActivation?.isActive &&
        navigator.canShare?.({ files: [file] }) &&
        navigator.share
      ) {
        try {
          await navigator.share({ files: [file], title: selected.title, text: "Relatório do serviço" });
          nativeShareCompleted = true;
        } catch (cause) {
          const errorName = cause instanceof DOMException ? cause.name : "";
          if (errorName === "AbortError") nativeShareCancelled = true;
          else if (errorName !== "NotAllowedError") throw cause;
        }
      }
      if (nativeShareCompleted || nativeShareCancelled) {
        shareWindow?.close();
      } else {
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = file.name;
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        if (shareWindow) shareWindow.location.href = whatsappUrl;
        setNotice("PDF baixado. Anexe o arquivo na conversa do WhatsApp.");
      }
      const fresh = await api.report(selected.id);
      setSelected(fresh);
      setTitle(fresh.title);
      setDescription(fresh.description);
      setLocationLabel(fresh.location_label ?? "");
      setPhotoCaptions(captionsFor(fresh));
      await loadDashboard();
    } catch (e) {
      shareWindow?.close();
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function openReport(report: Report) {
    setSelected(report);
    setPhotos([]);
    setTitle(report.title);
    setDescription(report.description);
    setLocationLabel(report.location_label ?? "");
    setPhotoCaptions(captionsFor(report));
    setError("");
    setScreen("detail");
  }

  async function reopenReport() {
    if (!selected) return;
    setLoading(true);
    setError("");
    try {
      const report = await api.reopenReport(selected.id);
      setSelected(report);
      setTitle(report.title);
      setDescription(report.description);
      setLocationLabel(report.location_label ?? "");
      setPhotoCaptions(captionsFor(report));
      setPhotos([]);
      setNotice("Relatório reaberto para correção. Gere o PDF novamente para concluir.");
      await loadDashboard();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  const clientName = (id: string) => clients.find((client) => client.id === id)?.name ?? "Cliente";
  const photoTile = (
    pairIndex: number,
    stage: PhotoStage,
    file?: File,
    photo?: Report["pairs"][number]["before"],
  ) => (
    <div className="photo-slot" key={stage}>
      {selected?.status === "draft" ? (
        <label className={`photo-tile ${file ? "selected" : ""}`}>
          {file ? null : photo && photoUrls[photo.id] ? (
            <img className="photo-preview" src={photoUrls[photo.id]} alt={`Etapa ${pairIndex}, ${stage}`} />
          ) : null}
          <span className="photo-stage">{stage === "before" ? "ANTES" : "DEPOIS"}</span>
          <span className="photo-prompt">
            {file?.name ?? (photo ? "Foto salva — toque para substituir" : "Toque para fotografar")}
          </span>
          <span className="photo-action"><Plus size={17} /> {file || photo ? "Trocar foto" : "Adicionar foto"}</span>
          <input type="file" accept="image/*" capture="environment" onChange={(e) => choosePhoto(pairIndex, stage, e)} />
        </label>
      ) : photo ? (
        <div className="saved-tile has-photo">
          {photoUrls[photo.id] ? <img className="photo-preview" src={photoUrls[photo.id]} alt={`Etapa ${pairIndex}, ${stage}`} /> : <Check size={18} />}
          <span>{stage === "before" ? "Antes" : "Depois"}</span>
        </div>
      ) : <div className="saved-tile"><X size={18} /> Foto pendente</div>}
      {selected?.status === "draft" ? (
        <label className="photo-caption-field">Legenda / Identificação da foto
          <input
            value={photoCaptions[captionKey(pairIndex, stage)] ?? ""}
            onChange={(event) => setPhotoCaptions((captions) => ({
              ...captions,
              [captionKey(pairIndex, stage)]: event.target.value,
            }))}
            placeholder={stage === "before" ? "Ex.: Canteiro da entrada antes da poda" : "Ex.: Canteiro da entrada após a poda"}
            maxLength={240}
          />
        </label>
      ) : photo?.caption ? <p className="photo-caption-display">Legenda: {photo.caption}</p> : null}
    </div>
  );
  const addPhotoPair = () => {
    if (!selected) return;
    const indices = [...selected.pairs.map((pair) => pair.pair_index), ...photos.map((pair) => pair.pair_index)];
    const nextIndex = Math.max(0, ...indices) + 1;
    if (nextIndex > 50) {
      setError("Este relatório já atingiu o limite de 50 etapas.");
      return;
    }
    setPhotos((items) => [...items, { pair_index: nextIndex }]);
  };

  return (
    <main className="app-shell">
      {screen === "auth" ? (
        <section className="auth-page">
          <div className="brand-mark"><Leaf size={24} /><span><b>JI JARDINAGEM & PAISAGISMO</b></span></div>
          <div className="auth-card">
            <p className="eyebrow">RELATÓRIOS DE CAMPO</p>
            <h1>{authMode === "forgot" ? "Recuperar acesso" : authMode === "reset" ? "Definir nova senha" : authMode === "register" ? "Criar sua conta" : "Bom te ver por aqui"}</h1>
            <p className="muted">{authMode === "forgot" ? "Se seu e-mail estiver cadastrado, enviaremos as instruções." : authMode === "reset" ? "Escolha uma senha segura para sua conta." : "Registre o serviço. Mostre a diferença."}</p>
            <form onSubmit={submitAuth} className="stack">
              {authMode !== "reset" && <label>E-mail<input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>}
              {authMode === "reset" && <label>Código recebido<input value={resetToken} onChange={(e) => setResetToken(e.target.value)} required /></label>}
              {authMode !== "forgot" && <label>Senha<input type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required /></label>}
              <button className="button primary full" disabled={loading}>{loading ? "Aguarde..." : authMode === "forgot" ? "Enviar instruções" : authMode === "reset" ? "Atualizar senha" : authMode === "register" ? "Criar conta" : "Entrar"}<ArrowRight size={18} /></button>
            </form>
            {error && <p role="alert" className="auth-error">{error}</p>}
            {notice && <p className="notice">{notice}</p>}
            <div className="auth-links">
              {authMode === "login" && <button className="text-button" onClick={() => setAuthMode("forgot")}>Esqueci minha senha</button>}
              {(authMode === "login" || authMode === "register") && <button className="text-button" onClick={() => { setNotice(""); setAuthMode(authMode === "register" ? "login" : "register"); }}>{authMode === "register" ? "Já tenho uma conta" : "Criar uma conta"}</button>}
              {authMode === "forgot" && <button className="text-button" onClick={() => { setNotice(""); setAuthMode("login"); }}>Voltar ao login</button>}
            </div>
          </div>
          <p className="auth-foot">Seu trabalho bem cuidado, documentado.</p>
        </section>
      ) : (
        <>
          <header className="topbar">
            <div className="brand-mark compact"><Leaf size={21} /><span><b>JI JARDINAGEM & PAISAGISMO </b></span></div>
            <button className="icon-button" aria-label="Sair" onClick={() => { api.logout(); setIsAdmin(false); setScreen("auth"); }}><LogOut size={19} /></button>
          </header>
          <div className="content">
            {screen === "list" && <>
              <div className="page-heading"><div><p className="eyebrow">SEU TRABALHO, EM BOAS MÃOS</p><h1>Relatórios</h1><p className="muted">Acompanhe os serviços realizados.</p></div><div className="heading-actions">{isAdmin && <button className="button secondary desktop-only" onClick={openAdmin}><LayoutDashboard size={18} /> Painel admin</button>}<button className="button primary desktop-only" onClick={startNewReport}><Plus size={18} /> Novo relatório</button></div></div>
              <button className="button primary full mobile-only" onClick={startNewReport}><Plus size={18} /> Novo relatório</button>
              {reports.length === 0 ? <div className="empty"><div className="empty-icon"><FileText /></div><h2>Comece pelo primeiro serviço</h2><p>Crie um relatório e registre o antes e depois do seu trabalho.</p><button className="button primary" onClick={startNewReport}>Criar relatório <ArrowRight size={18} /></button></div> :
                <div className="report-list">{reports.map((report) => <button className="report-card" key={report.id} onClick={() => openReport(report)}>
                  <div className="report-icon"><FileText size={20} /></div><div className="report-card-copy"><div className="card-title-row"><strong>{report.title}</strong><span className={`status ${report.status}`}>{report.status === "draft" ? "Rascunho" : "Concluído"}</span></div><span>{clientName(report.client_id)}</span><small>{new Date(report.created_at).toLocaleDateString("pt-BR")} · {report.pairs.filter((p) => p.complete).length} pares de fotos</small></div><ArrowRight className="card-arrow" size={18} />
                </button>)}</div>}
            </>}
            {screen === "new" && <section className="form-page">
              <button className="back-button" onClick={() => setScreen("list")}><ArrowLeft size={17} /> Relatórios</button>
              <p className="eyebrow">NOVO SERVIÇO</p><h1>Criar relatório</h1><p className="muted">Preencha os detalhes. Você poderá adicionar fotos em seguida.</p>
              <form className="stack form-card" onSubmit={createReport}>
                <label>Cliente
                  <select value={clientId} onChange={(e) => setClientId(e.target.value)} required>
                    <option value="">Selecione um cliente</option>{clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
                  </select>
                </label>
                <details className="add-client"><summary><Plus size={16} /> Cadastrar novo cliente</summary><div className="inline-fields"><input placeholder="Nome do cliente" value={newClientName} onChange={(e) => setNewClientName(e.target.value)} /><input placeholder="Telefone (opcional)" value={newClientPhone} onChange={(e) => setNewClientPhone(e.target.value)} /><button type="button" className="button secondary" onClick={addClient}>Adicionar</button></div></details>
                <label>Serviço realizado<input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Manutenção do jardim" required maxLength={120} /></label>
                <label>Local / Área <span className="optional">opcional</span><input value={locationLabel} onChange={(e) => setLocationLabel(e.target.value)} placeholder="Ex.: Jardim frontal, Canteiro lateral, Área da piscina" maxLength={160} /></label>
                <label>Descrição <span className="optional">opcional</span><textarea rows={4} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Descreva brevemente o trabalho realizado..." /></label>
                <button className="button primary full" disabled={loading}>Continuar para fotos <ArrowRight size={18} /></button>
              </form>
            </section>}
            {screen === "detail" && selected && <section className="form-page">
              <button className="back-button" onClick={() => { setSelected(null); setPhotoUrls({}); setScreen("list"); loadDashboard().catch((e: Error) => setError(e.message)); }}><ArrowLeft size={17} /> Relatórios</button>
              <div className="detail-heading"><div><p className="eyebrow">{clientName(selected.client_id)}</p>
                {selected.status === "draft" ? (
                  <div className="stack detail-edit-fields">
                    <label>Serviço realizado<input value={title} onChange={(event) => setTitle(event.target.value)} required maxLength={120} /></label>
                    <label>Descrição <span className="optional">opcional</span><textarea rows={3} value={description} onChange={(event) => setDescription(event.target.value)} maxLength={2000} /></label>
                  </div>
                ) : <><h1>{selected.title}</h1><p className="muted">{selected.description || "Sem descrição"} · {new Date(selected.created_at).toLocaleDateString("pt-BR")}</p></>}
              </div><span className={`status ${selected.status}`}>{selected.status === "draft" ? "Rascunho" : "Concluído"}</span></div>
              {selected.status === "completed" && <button className="button secondary full" onClick={reopenReport} disabled={loading}><Pencil size={17} /> Editar relatório</button>}
              {selected.status === "draft" ? <label className="report-location-field">Local / Área
                <input value={locationLabel} onChange={(event) => setLocationLabel(event.target.value)} placeholder="Ex.: Jardim frontal, Canteiro lateral, Área da piscina" maxLength={160} />
              </label> : <p className="report-location-summary"><strong>Local / Área:</strong> {selected.location_label || "—"}</p>}
              <div className="section-title"><div><h2>Fotos comparativas</h2><p className="muted">Adicione cada etapa em pares Antes e Depois.</p></div></div>
              <div className="photo-pairs">
                {selected.pairs.map((pair) => {
                  const pending = photos.find((item) => item.pair_index === pair.pair_index);
                  return <div className="photo-pair" key={pair.pair_index}><span className="pair-label">Etapa {pair.pair_index}</span><div className="pair-tiles">
                    {photoTile(pair.pair_index, "before", pending?.before, pair.before)}
                    {photoTile(pair.pair_index, "after", pending?.after, pair.after)}
                  </div></div>;
                })}
                {selected.status === "draft" && photos.filter((pair) => !selected.pairs.some((saved) => saved.pair_index === pair.pair_index)).map((pair) => <div className="photo-pair" key={`new-${pair.pair_index}`}>
                  <span className="pair-label">Etapa {pair.pair_index}</span><div className="pair-tiles">{photoTile(pair.pair_index, "before", pair.before)}{photoTile(pair.pair_index, "after", pair.after)}</div>
                </div>)}
              </div>
              {selected.status === "draft" && <div className="photo-actions"><button className="button secondary" onClick={addPhotoPair}><Plus size={17} /> Adicionar etapa</button><button className="button secondary" onClick={saveReportDetails} disabled={loading}>Salvar alterações</button><button className="button primary" onClick={uploadAndRefresh} disabled={loading || !photos.some((p) => p.before || p.after)}>{loading ? "Salvando..." : "Salvar fotos"} <Check size={17} /></button></div>}
              <div className="pdf-panel"><div className="pdf-icon"><FileText /></div><div><strong>{selected.status === "completed" ? "Relatório concluído" : "Pronto para gerar o PDF?"}</strong><p>{selected.status === "completed" ? "Seu PDF está pronto para baixar ou compartilhar." : photos.some((pair) => pair.before || pair.after) ? "Salve as fotos selecionadas antes de gerar o PDF." : "É necessário pelo menos um par completo de fotos."}</p></div><button className="button primary" onClick={downloadPdf} disabled={loading || (selected.status === "draft" && photos.some((pair) => pair.before || pair.after))}>{loading ? "Gerando..." : selected.status === "completed" ? "Baixar PDF" : "Gerar PDF"} <ArrowRight size={17} /></button></div>
              {selected.status === "completed" && <button className="button whatsapp full" onClick={sharePdf} disabled={loading}>Compartilhar PDF pelo WhatsApp</button>}
            </section>}
            {screen === "admin" && isAdmin && <AdminPanel onBack={() => { setScreen("list"); loadDashboard().catch((e: Error) => setError(e.message)); }} />}
            {error && <div role="alert" className="toast error">{error}<button onClick={() => setError("")}><X size={16} /></button></div>}
            {notice && <div role="status" className="toast">{notice}<button onClick={() => setNotice("")}><X size={16} /></button></div>}
          </div>
          <nav className="bottom-nav"><button onClick={() => setScreen("list")} className={screen === "list" ? "active" : ""}><FileText size={20} />Relatórios</button><button onClick={startNewReport} className={screen === "new" ? "active" : ""}><Plus size={20} />Novo</button>{isAdmin && <button onClick={openAdmin} className={screen === "admin" ? "active" : ""}><LayoutDashboard size={20} />Admin</button>}</nav>
        </>
      )}
    </main>
  );
}
