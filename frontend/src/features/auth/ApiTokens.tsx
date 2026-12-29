import { Check, Copy, KeyRound, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { useApiTokens, useCreateToken, useRevokeToken, type ApiTokenInfo } from "../../api/auth";
import { useTasks } from "../../api/hooks";
import { useToast } from "../../components/Toast";
import { Badge, Button, EmptyState, ErrorBox, Field, Input, Select, Spinner } from "../../components/ui";
import { copyText } from "../../lib/clipboard";
import { formatDateTime } from "../../lib/format";
import { useConfirm } from "../../components/Confirm";

type NewToken = ApiTokenInfo & { token: string };

function CreatedToken({ created, onClose }: { created: NewToken; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const { token } = created;
  const base = `${window.location.origin}/api/v1`;
  const auth = `-H "Authorization: Bearer ${token}"`;
  const examples = [
    created.can_trigger && {
      label: "Disparar uma tarefa:",
      code: `curl -X POST ${auth} ${base}/trigger/tasks/${created.task_id ?? "<id-da-tarefa>"}`,
    },
    created.can_read && {
      label: "Consultar o que está rodando, a fila e as próximas execuções:",
      code: `curl ${auth} ${base}/status`,
    },
    created.can_read_logs && {
      label: "Ler o log de uma execução:",
      code: `curl ${auth} ${base}/runs/<id-da-execucao>/log.txt`,
    },
  ].filter((e) => e !== false);
  return (
    <div className="space-y-3 rounded-md bg-emerald-50 p-4 ring-1 ring-emerald-200" role="status">
      <p className="text-sm font-medium text-emerald-900">
        Token criado. Copie agora: ele não será exibido novamente.
      </p>
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 truncate rounded bg-white px-2 py-1.5 font-mono text-xs ring-1 ring-emerald-200" data-testid="new-token">
          {token}
        </code>
        <Button
          size="sm"
          icon={copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
          onClick={async () => {
            await copyText(token);
            setCopied(true);
          }}
        >
          {copied ? "Copiado" : "Copiar"}
        </Button>
      </div>
      {examples.map((e) => (
        <div key={e.label}>
          <p className="mb-1 text-xs text-emerald-900">{e.label}</p>
          <pre className="overflow-x-auto rounded bg-slate-900 p-2 font-mono text-[11px] text-slate-100">{e.code}</pre>
        </div>
      ))}
      <Button size="sm" variant="ghost" onClick={onClose}>
        Fechar
      </Button>
    </div>
  );
}

function Permission({
  id,
  label,
  hint,
  checked,
  disabled,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className={`flex items-start gap-2 ${disabled ? "opacity-50" : ""}`}>
      <input
        id={id}
        type="checkbox"
        className="mt-0.5 size-4"
        checked={checked}
        disabled={disabled}
        aria-describedby={`${id}-hint`}
        onChange={(e) => onChange(e.target.checked)}
      />
      <div>
        <label htmlFor={id} className="text-sm font-medium text-slate-700">
          {label}
        </label>
        <p id={`${id}-hint`} className="text-xs text-slate-500">
          {hint}
        </p>
      </div>
    </div>
  );
}

function permissionsText(t: ApiTokenInfo): string {
  return [
    t.can_trigger && (t.task_name ? `disparar só “${t.task_name}”` : "disparar qualquer tarefa"),
    t.can_read && "consultar",
    t.can_read_logs && "ler logs",
  ]
    .filter(Boolean)
    .join(", ");
}

export function ApiTokens() {
  const toast = useToast();
  const { data, isLoading, error } = useApiTokens();
  const { data: tasks } = useTasks();
  const create = useCreateToken();
  const revoke = useRevokeToken();
  const [name, setName] = useState("");
  const confirm = useConfirm();
  const [taskId, setTaskId] = useState<number | null>(null);
  const [canTrigger, setCanTrigger] = useState(true);
  const [canRead, setCanRead] = useState(false);
  const [canReadLogs, setCanReadLogs] = useState(false);
  const [created, setCreated] = useState<NewToken | null>(null);
  // Queries show every task, so a token limited to one task can only trigger it.
  const limitable = canTrigger && !canRead;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate(
      {
        name,
        task_id: limitable ? taskId : null,
        can_trigger: canTrigger,
        can_read: canRead,
        can_read_logs: canRead && canReadLogs,
      },
      {
        onSuccess: (t) => {
          setCreated(t);
          setName("");
          setTaskId(null);
          setCanTrigger(true);
          setCanRead(false);
          setCanReadLogs(false);
        },
        onError: toast.error,
      },
    );
  };

  return (
    <div className="space-y-5">
      <p className="text-sm text-slate-600">
        Tokens permitem que scripts, painéis e outros sistemas usem o RTS sem usuário e senha: para{" "}
        <strong>disparar</strong> tarefas (
        <code className="rounded bg-slate-100 px-1 text-xs">POST /api/v1/trigger/tasks/&lt;id&gt;</code>) ou{" "}
        <strong>consultar</strong> o que está rodando e as próximas execuções (
        <code className="rounded bg-slate-100 px-1 text-xs">GET /api/v1/status</code>). Eles nunca alteram cadastros nem
        leem variáveis e configurações. Todos os endereços estão na{" "}
        <a href="/api/docs" target="_blank" rel="noreferrer" className="text-indigo-600 hover:underline">
          documentação da API
        </a>
        .
      </p>

      {created ? (
        <CreatedToken created={created} onClose={() => setCreated(null)} />
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="Nome" htmlFor="token-name">
            <Input id="token-name" required maxLength={100} placeholder="ex.: painel do Power BI" className="max-w-sm" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <fieldset className="space-y-3">
            <legend className="mb-2 text-sm font-medium text-slate-700">O que o token pode fazer</legend>
            <Permission id="token-can-trigger" label="Disparar tarefas" hint="Inicia execuções." checked={canTrigger} onChange={setCanTrigger} />
            <Permission
              id="token-can-read"
              label="Consultar"
              hint="Somente leitura: o que está rodando, a fila, as próximas execuções, as tarefas (com seus comandos) e o histórico."
              checked={canRead}
              onChange={setCanRead}
            />
            <Permission
              id="token-can-read-logs"
              label="Ler os logs das execuções"
              hint="Exige “Consultar”. Os logs podem conter dados sensíveis que as tarefas imprimem."
              checked={canRead && canReadLogs}
              disabled={!canRead}
              onChange={setCanReadLogs}
            />
          </fieldset>
          {limitable && (
            <Field label="Pode disparar" htmlFor="token-task">
              <Select id="token-task" className="max-w-sm" value={taskId ?? ""} onChange={(e) => setTaskId(e.target.value ? Number(e.target.value) : null)}>
                <option value="">Qualquer tarefa</option>
                {tasks?.map((t) => (
                  <option key={t.id} value={t.id}>
                    Só “{t.name}”
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Button variant="primary" type="submit" disabled={!canTrigger && !canRead} loading={create.isPending} icon={<Plus className="size-4" />}>
            Criar token
          </Button>
        </form>
      )}

      {isLoading && <Spinner />}
      <ErrorBox error={error} />
      {data?.length === 0 && <EmptyState>Nenhum token criado.</EmptyState>}
      {data && data.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase text-slate-500">
                <th className="pb-2 pr-3 font-medium">Nome</th>
                <th className="pb-2 pr-3 font-medium">Token</th>
                <th className="pb-2 pr-3 font-medium">Permissões</th>
                <th className="pb-2 pr-3 font-medium">Último uso</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.map((t) => (
                <tr key={t.id} className={t.revoked_at ? "text-slate-400" : undefined}>
                  <td className="py-2 pr-3 font-medium">
                    <KeyRound className="mr-1 inline size-3.5 text-slate-400" />
                    {t.name}
                  </td>
                  <td className="py-2 pr-3 font-mono text-xs">{t.prefix}…</td>
                  <td className="py-2 pr-3 text-xs">{permissionsText(t)}</td>
                  <td className="py-2 pr-3 text-xs">{t.last_used_at ? formatDateTime(t.last_used_at) : "nunca"}</td>
                  <td className="py-2 text-right">
                    {t.revoked_at ? (
                      <Badge>revogado</Badge>
                    ) : (
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Revogar ${t.name}`}
                        icon={<Trash2 className="size-3.5 text-red-500" />}
                        onClick={async () => {
                          const ok = await confirm({
                            title: `Revogar o token "${t.name}"?`,
                            message: <p>Scripts e integrações que usam este token deixarão de funcionar.</p>,
                            confirmLabel: "Revogar",
                            tone: "danger",
                          });
                          if (!ok) return;
                          revoke.mutate(t.id, { onSuccess: () => toast.success("Token revogado."), onError: toast.error });
                        }}
                      >
                        Revogar
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
