// A select that never cuts its text. The button shows the current choice on one line (ellipsis, with the full text as
// a tooltip, when it doesn't fit). The list is as wide as its longest option and opens up or down, whichever has room.
// Keyboard: arrows, Home/End, Enter/Space, Escape, and typing the first letters of an option.
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "./Icons.jsx";

const LIST_MAX = 360; // the list's max-height in app.css (.sel-pop): seven two-line options without scrolling

const GAP = 6; // between the button and the list
const EDGE = 12; // the list keeps this far from the window's edges

/**
 * Where the list goes, as fixed-position CSS (so a card with overflow:hidden can't clip it): below the button unless
 * only the space above fits it, left edges aligned unless that would run off the right of the window.
 */
export function placement(rect, listHeight, listWidth, viewport) {
  const need = Math.min(listHeight, LIST_MAX) + GAP + EDGE;
  const below = viewport.height - rect.bottom;
  const up = below < need && rect.top > below;
  const overflowsRight = rect.left + listWidth > viewport.width - EDGE;
  const style = { minWidth: rect.width, maxHeight: Math.max(120, Math.min(LIST_MAX, (up ? rect.top : below) - GAP - EDGE)) };
  if (up) style.bottom = viewport.height - rect.top + GAP;
  else style.top = rect.bottom + GAP;
  if (overflowsRight) style.right = Math.max(EDGE, viewport.width - rect.right);
  else style.left = Math.max(EDGE, rect.left);
  return style;
}

/** The next enabled option from `from` in direction `step` (no wrap-around); `from` itself if there is none. */
export function nextEnabled(options, from, step) {
  for (let i = from + step; i >= 0 && i < options.length; i += step) if (!options[i].disabled) return i;
  return from;
}

/** The first enabled option whose label starts with `typed`, searching from the option after `from`. */
export function typeahead(options, typed, from) {
  const t = typed.toLowerCase();
  for (let n = 1; n <= options.length; n++) {
    const i = (from + n) % options.length;
    if (!options[i].disabled && String(options[i].label).toLowerCase().startsWith(t)) return i;
  }
  return -1;
}

/**
 * options: [{ value, label, sub?, disabled? }]
 * label: the accessible name. prefix: quiet text before the value ("Claim"). variant "chip": the small grey chip
 * used inside the chat composer. block: fill the width of the container.
 */
export default function Select({ value, onChange, options, label, prefix, placeholder = "Choose…", variant, block = false, disabled = false, id }) {
  const auto = useId();
  const base = id || `sel-${auto}`;
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [place, setPlace] = useState(null);
  const root = useRef(null);
  const btn = useRef(null);
  const list = useRef(null);
  const typed = useRef({ text: "", at: 0 });
  const selected = options.findIndex((o) => o.value === value);
  const current = selected >= 0 ? options[selected] : null;

  const show = () => {
    if (disabled || !options.length) return;
    setActive(selected >= 0 ? selected : nextEnabled(options, -1, 1));
    setOpen(true);
  };
  const close = () => setOpen(false);
  const pick = (i) => {
    const o = options[i];
    if (!o || o.disabled) return;
    close();
    if (o.value !== value) onChange(o.value);
  };

  // measure before paint, so the list never flashes in the wrong place
  useLayoutEffect(() => {
    if (!open || !btn.current || !list.current) {
      setPlace(null);
      return;
    }
    setPlace(placement(btn.current.getBoundingClientRect(), list.current.scrollHeight, list.current.offsetWidth, { width: window.innerWidth, height: window.innerHeight }));
  }, [open, options.length]);

  // the list is fixed to the window, so it closes when anything behind it moves
  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => root.current && !root.current.contains(e.target) && close();
    const scrolled = (e) => !(list.current && list.current.contains(e.target)) && close();
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", scrolled, true);
    return () => {
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", scrolled, true);
    };
  }, [open]);

  useEffect(() => {
    if (open && active >= 0 && list.current) list.current.children[active]?.scrollIntoView({ block: "nearest" });
  }, [open, active]);

  const onKeyDown = (e) => {
    if (disabled) return;
    const k = e.key;
    if (!open) {
      if (k === "ArrowDown" || k === "ArrowUp" || k === "Enter" || k === " ") {
        e.preventDefault();
        show();
      }
      return;
    }
    if (k === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (k === "Tab") {
      close();
    } else if (k === "ArrowDown") {
      e.preventDefault();
      setActive((a) => nextEnabled(options, a, 1));
    } else if (k === "ArrowUp") {
      e.preventDefault();
      setActive((a) => nextEnabled(options, a, -1));
    } else if (k === "Home") {
      e.preventDefault();
      setActive(nextEnabled(options, -1, 1));
    } else if (k === "End") {
      e.preventDefault();
      setActive(nextEnabled(options, options.length, -1));
    } else if (k === "Enter" || k === " ") {
      e.preventDefault();
      pick(active);
    } else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const now = Date.now();
      typed.current = { text: now - typed.current.at > 600 ? k : typed.current.text + k, at: now };
      const i = typeahead(options, typed.current.text, typed.current.text.length > 1 ? active - 1 : active);
      if (i >= 0) setActive(i);
    }
  };

  return (
    <span className={`sel${block ? " block" : ""}`} ref={root}>
      <button
        ref={btn}
        id={base}
        type="button"
        role="combobox"
        className={`sel-btn${variant === "chip" ? " chip" : ""}`}
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${base}-list`}
        aria-activedescendant={open && active >= 0 ? `${base}-o${active}` : undefined}
        title={current ? String(current.label) : undefined}
        disabled={disabled}
        onClick={() => (open ? close() : show())}
        onKeyDown={onKeyDown}
      >
        {prefix ? <span className="sel-pre">{prefix}</span> : null}
        <span className={`sel-val${current ? "" : " ph"}`}>{current ? current.label : placeholder}</span>
        <Icon name="chev" size={variant === "chip" ? 14 : 16} width={2} className="sel-caret" />
      </button>
      {open ? (
        <ul ref={list} id={`${base}-list`} role="listbox" aria-label={label} className="sel-pop" style={place || { visibility: "hidden", top: 0, left: 0 }}>
          {options.map((o, i) => (
            <li
              key={o.value}
              id={`${base}-o${i}`}
              role="option"
              className="sel-opt"
              aria-selected={i === selected}
              aria-disabled={o.disabled || undefined}
              data-active={i === active}
              onPointerMove={() => !o.disabled && i !== active && setActive(i)}
              onPointerDown={(e) => e.preventDefault()}
              onClick={() => pick(i)}
            >
              <span className="sel-opt-text">
                <span>{o.label}</span>
                {o.sub ? <small>{o.sub}</small> : null}
              </span>
              <span className="sel-check">{i === selected ? <Icon name="check" size={15} width={2.6} /> : null}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </span>
  );
}
