import { Copy, Search, X } from "lucide-react";
import { useId, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { useTree } from "../../api/hooks";
import { Button, Card, Checkbox, cx } from "../../components/ui";

interface Option {
  id: number;
  name: string;
  path: string; // "Grupo / Subcategoria"
}

interface Section {
  label: string;
  options: Option[];
}

/** Lowercase, without accents: "Estoque Veículo" matches "estoque veiculo". */
function normalize(text: string): string {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

/**
 * "Copiar de outra tarefa": a search box listing every task, the ones of the
 * subcategory being edited first. Type part of a name to filter (↑ ↓ Enter, Esc).
 */
export function CopyFromPicker({
  subcategoryId,
  value,
  onChange,
  variableCount,
  copyVariables,
  onCopyVariables,
}: {
  subcategoryId: number;
  value: number;
  onChange: (taskId: number) => void;
  variableCount: number;
  copyVariables: boolean;
  onCopyVariables: (copy: boolean) => void;
}) {
  const { data: tree } = useTree();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();

  // Same subcategory first, then the others by "Grupo / Subcategoria".
  const all = useMemo<Section[]>(() => {
    const own: Option[] = [];
    let ownLabel = "Desta subcategoria";
    const others: Section[] = [];
    for (const group of tree ?? []) {
      for (const sub of group.subcategories) {
        const path = `${group.name} / ${sub.name}`;
        const options = sub.tasks.map((t) => ({ id: t.id, name: t.name, path }));
        if (sub.id === subcategoryId) {
          own.push(...options);
          ownLabel = `Desta subcategoria (${sub.name})`;
        } else if (options.length) {
          others.push({ label: path, options });
        }
      }
    }
    return own.length ? [{ label: ownLabel, options: own }, ...others] : others;
  }, [tree, subcategoryId]);

  const sections = useMemo(() => {
    const words = normalize(query).split(/\s+/).filter(Boolean);
    if (!words.length) return all;
    return all
      .map((s) => ({
        ...s,
        options: s.options.filter((o) => {
          const haystack = normalize(`${o.name} ${o.path}`);
          return words.every((w) => haystack.includes(w));
        }),
      }))
      .filter((s) => s.options.length);
  }, [all, query]);

  const flat = sections.flatMap((s) => s.options);
  const selected = all.flatMap((s) => s.options).find((o) => o.id === value);

  const choose = (option: Option) => {
    onChange(option.id);
    setQuery("");
    setOpen(false);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((i) => Math.min(i + 1, flat.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      if (open && flat[active]) {
        e.preventDefault(); // don't submit the task form
        choose(flat[active]);
      }
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };

  return (
    <Card>
      <div className="space-y-2">
        <label htmlFor="task-copy-from" className="block text-sm font-medium text-slate-700">
          Copiar de outra tarefa (opcional)
        </label>

        {value > 0 ? (
          <div
            className="flex flex-wrap items-center gap-2 rounded-md bg-indigo-50 px-3 py-2 text-sm ring-1 ring-indigo-200"
            data-testid="copy-from-selected"
          >
            <Copy className="size-4 text-indigo-600" />
            <span className="text-slate-700">
              Copiando de <strong>{selected?.name ?? `tarefa #${value}`}</strong>
              {selected && <span className="text-slate-500"> — {selected.path}</span>}
            </span>
            <span className="ml-auto flex gap-1">
              <Button
                size="sm"
                onClick={() => {
                  onChange(0);
                  setOpen(true);
                  setTimeout(() => input.current?.focus(), 0);
                }}
              >
                Trocar
              </Button>
              <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} onClick={() => onChange(0)}>
                Não copiar
              </Button>
            </span>
          </div>
        ) : (
          <div>
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-slate-400" />
              <input
                ref={input}
                id="task-copy-from"
                type="text"
                role="combobox"
                aria-expanded={open}
                aria-controls={listId}
                aria-autocomplete="list"
                aria-activedescendant={open && flat[active] ? `${listId}-${flat[active].id}` : undefined}
                autoComplete="off"
                placeholder="Buscar tarefa pelo nome..."
                className="block w-full rounded-md border-0 bg-white py-1.5 pr-2.5 pl-8 text-sm text-slate-900 shadow-sm ring-1 ring-slate-300 ring-inset placeholder:text-slate-400 focus:ring-2 focus:ring-indigo-500"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActive(0);
                  setOpen(true);
                }}
                onFocus={() => setOpen(true)}
                onBlur={() => setTimeout(() => setOpen(false), 150)}
                onKeyDown={onKeyDown}
              />
            </div>
            {open && (
              <div
                id={listId}
                role="listbox"
                aria-label="Tarefas"
                // In the flow (not floating): the card around it would clip a floating list.
                className="mt-1 max-h-72 w-full overflow-y-auto rounded-md bg-white py-1 shadow-sm ring-1 ring-slate-200"
              >
                {flat.length === 0 ? (
                  <p className="px-3 py-2 text-sm text-slate-500">Nenhuma tarefa encontrada.</p>
                ) : (
                  sections.map((section) => (
                    <div key={section.label} role="group" aria-label={section.label}>
                      <p className="sticky top-0 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-500">
                        {section.label}
                      </p>
                      {section.options.map((option) => {
                        const index = flat.indexOf(option);
                        return (
                          <div
                            key={option.id}
                            id={`${listId}-${option.id}`}
                            role="option"
                            aria-selected={index === active}
                            onMouseDown={(e) => e.preventDefault()} // keep focus, then choose
                            onMouseEnter={() => setActive(index)}
                            onClick={() => choose(option)}
                            className={cx(
                              "cursor-pointer px-3 py-1.5 text-sm text-slate-800",
                              index === active && "bg-indigo-50 text-indigo-800",
                            )}
                          >
                            {option.name}
                          </div>
                        );
                      })}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        )}
        <p className="text-xs text-slate-500">
          Preenche o formulário com os dados da tarefa escolhida. Revise o nome antes de salvar.
        </p>

        {value > 0 && variableCount > 0 && (
          <Checkbox
            label={`Copiar também as variáveis da tarefa (${variableCount})`}
            checked={copyVariables}
            onChange={onCopyVariables}
          />
        )}
      </div>
    </Card>
  );
}
