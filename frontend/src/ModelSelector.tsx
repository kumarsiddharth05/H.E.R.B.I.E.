
import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import type { ModelOption } from "./api";
import styles from "./workspace.module.css";

interface ModelChoice extends ModelOption {
  label: string;
  value: string;
}

interface ModelGroup {
  name: string;
  choices: ModelChoice[];
}

interface ModelSelectorProps {
  groups: ModelGroup[];
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}

export function ModelSelector({
  groups,
  value,
  disabled,
  onChange,
}: ModelSelectorProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");

  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);

  const currentGroup = groups.find(group =>
    group.choices.some(model => model.value === value)
  );

  const selected = currentGroup?.choices.find(
    model => model.value === value
  );

  const query = search.trim().toLowerCase();

  const filtered = groups
    .map(group => ({
      ...group,
      choices: group.choices.filter(model =>
        `${group.name} ${model.label}`
          .toLowerCase()
          .includes(query)
      ),
    }))
    .filter(group => group.choices.length > 0);

  function close(restoreFocus = false) {
    setOpen(false);
    setSearch("");

    if (restoreFocus) {
      trigger.current?.focus();
    }
  }

  useEffect(() => {
    if (!open) return;

    searchInput.current?.focus();

    function dismiss(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) {
        setOpen(false);
        setSearch("");
      }
    }

    document.addEventListener("pointerdown", dismiss);

    return () => {
      document.removeEventListener("pointerdown", dismiss);
    };
  }, [open]);

  useEffect(() => {
    if (disabled) {
      setOpen(false);
      setSearch("");
    }
  }, [disabled]);

  return (
    <div
      ref={root}
      className={styles.modelSelector}
      onBlur={event => {
        if (
          !event.currentTarget.contains(
            event.relatedTarget as Node | null
          )
        ) {
          close();
        }
      }}
      onKeyDown={event => {
        if (event.key === "Escape" && open) {
          event.preventDefault();
          event.stopPropagation();
          close(true);
        }

        if (
          open &&
          ["ArrowDown", "ArrowUp"].includes(event.key)
        ) {
          event.preventDefault();

          const buttons = Array.from(
            root.current?.querySelectorAll<HTMLButtonElement>(
              "[data-model-option]:not(:disabled)"
            ) ?? []
          );

          if (!buttons.length) return;

          const active = buttons.indexOf(
            document.activeElement as HTMLButtonElement
          );

          const next =
            active === -1
              ? event.key === "ArrowDown"
                ? 0
                : buttons.length - 1
              : (
                  active +
                  (event.key === "ArrowDown" ? 1 : -1) +
                  buttons.length
                ) % buttons.length;

          buttons[next]?.focus();
        }
      }}
    >
      <button
        ref={trigger}
        type="button"
        className={styles.modelTrigger}
        disabled={disabled}
        aria-label="Answer provider"
        aria-expanded={open}
        aria-controls={open ? "model-picker" : undefined}
        title={
          selected
            ? `${currentGroup?.name} · ${selected.label}`
            : "Choose a model"
        }
        onClick={() => {
          if (open) {
            close();
          } else {
            setOpen(true);
          }
        }}
      >
        <span
          className={styles.modelStatusDot}
          data-state={selected?.availability_state}
          aria-hidden="true"
        />

        <span className={styles.modelTriggerLabel}>
          {selected
            ? `${currentGroup?.name} · ${selected.label}`
            : "Choose a model"}
        </span>

        <span
          className={styles.modelChevron}
          data-open={open}
        >
          <Icon name="chevron" size={15} />
        </span>
      </button>

      {open && (
        <div
          id="model-picker"
          className={styles.modelDropdown}
          role="group"
          aria-label="Available models"
        >
          <div className={styles.modelSearch}>
            <Icon name="search" size={16} />

            <input
              ref={searchInput}
              value={search}
              aria-label="Search models"
              placeholder="Find a model..."
              onChange={event =>
                setSearch(event.target.value)
              }
            />
          </div>

          <div className={styles.modelList}>
            {filtered.map(group => (
              <section
                key={group.name}
                className={styles.modelGroup}
                aria-label={group.name}
              >
                <div className={styles.modelGroupLabel}>
                  {group.name}
                </div>

                {group.choices.map(model => {
                  const active = model.value === value;

                  return (
                    <button
                      type="button"
                      key={model.value}
                      data-model-option
                      data-selected={active}
                      aria-pressed={active}
                      className={styles.modelChoice}
                      disabled={!model.available}
                      title={model.reason}
                      onClick={() => {
                        onChange(model.value);
                        close(true);
                      }}
                    >
                      <span className={styles.modelChoiceText}>
                        {model.label}

                        {!model.available && (
                          <small>
                            {model.availability_state
                              .replaceAll("_", " ")}
                          </small>
                        )}
                      </span>

                      {active && (
                        <Icon name="check" size={16} />
                      )}
                    </button>
                  );
                })}
              </section>
            ))}

            {!filtered.length && (
              <p className={styles.modelEmpty}>
                No matching models.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
