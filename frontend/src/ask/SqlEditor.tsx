import {
  autocompletion,
  closeBrackets,
  closeBracketsKeymap,
  completeFromList,
  ifNotIn,
} from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { PostgreSQL, schemaCompletionSource } from '@codemirror/lang-sql'
import {
  HighlightStyle,
  LanguageSupport,
  bracketMatching,
  syntaxHighlighting,
} from '@codemirror/language'
import { Compartment, EditorState, Prec } from '@codemirror/state'
import { EditorView, drawSelection, keymap, lineNumbers, placeholder } from '@codemirror/view'
import { tags } from '@lezer/highlight'
import { useEffect, useRef } from 'react'
import type { Table } from '../api'

interface Props {
  value: string
  onChange: (value: string) => void
  onRun: () => void
  tables: Table[]
  /** The id of the text that says how to run and how to leave. */
  describedBy: string
}

const colours = HighlightStyle.define([
  { tag: tags.keyword, color: 'var(--sql-keyword)' },
  { tag: [tags.string, tags.special(tags.string)], color: 'var(--sql-string)' },
  { tag: [tags.number, tags.bool, tags.null], color: 'var(--sql-number)' },
  { tag: tags.comment, color: 'var(--sql-comment)' },
])

const look = EditorView.theme({
  '&': { height: '100%', backgroundColor: 'transparent', color: 'var(--ink)' },
  '&.cm-focused': { outline: 'none' },
  '.cm-scroller': { font: '400 14.5px/23px var(--mono)', overflow: 'auto' },
  '.cm-content': { padding: '12px 0', caretColor: 'var(--ink)' },
  '.cm-line': { padding: '0 12px' },
  '.cm-gutters': {
    minWidth: '38px',
    backgroundColor: 'var(--sheet)',
    color: 'var(--sql-comment)',
    borderRight: '1px solid var(--margin)',
  },
  '.cm-lineNumbers .cm-gutterElement': { padding: '0 9px 0 6px' },
  '.cm-placeholder': { color: 'var(--soft-ink)' },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground':
    { backgroundColor: 'rgb(26 63 151 / 0.2)' },
  '.cm-tooltip': {
    backgroundColor: 'var(--sheet)',
    border: '1px solid var(--edge)',
    borderRadius: '0',
  },
  '.cm-tooltip.cm-tooltip-autocomplete > ul': { fontFamily: 'var(--mono)', fontSize: '14px' },
  '.cm-tooltip.cm-tooltip-autocomplete > ul > li': { padding: '4px 10px' },
  '.cm-tooltip-autocomplete ul li[aria-selected]': {
    backgroundColor: 'var(--pen-blue)',
    color: '#fff',
  },
})

const KEYWORDS =
  'SELECT FROM WHERE JOIN LEFT INNER ON GROUP ORDER BY HAVING LIMIT AS AND OR NOT IN IS NULL BETWEEN LIKE DISTINCT CASE WHEN THEN ELSE END ASC DESC UNION WITH SUM AVG COUNT MIN MAX ROUND COALESCE CAST'
    .split(' ')
    .map((label) => ({ label, type: 'keyword', boost: -1 }))

/** Colours, and suggestions: this dataset's tables and columns first, then everyday SQL words. */
function language(tables: Table[]) {
  const columns = [...new Set(tables.flatMap((t) => t.columns.map((c) => c.name)))]
  const words = [...columns.map((label) => ({ label, type: 'property', boost: 1 })), ...KEYWORDS]
  const afterDot = schemaCompletionSource({
    dialect: PostgreSQL,
    schema: Object.fromEntries(tables.map((t) => [t.name, t.columns.map((c) => c.name)])),
  })
  const { data } = PostgreSQL.language
  return new LanguageSupport(PostgreSQL.language, [
    data.of({ autocomplete: afterDot }),
    data.of({
      autocomplete: ifNotIn(['String', 'LineComment', 'BlockComment', '.'], (context) =>
        context.matchBefore(/\.\w*/) ? null : completeFromList(words)(context),
      ),
    }),
  ])
}

/** The SQL editor. Escape then Tab leaves it, which is built into CodeMirror. */
export default function SqlEditor({ value, onChange, onRun, tables, describedBy }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const editor = useRef<{ view: EditorView; suggestions: Compartment } | null>(null)
  const latest = useRef({ onChange, onRun, value, tables })
  useEffect(() => {
    latest.current = { onChange, onRun, value, tables }
  })

  useEffect(() => {
    if (!box.current) return
    const suggestions = new Compartment()
    const view = new EditorView({
      parent: box.current,
      state: EditorState.create({
        doc: latest.current.value,
        extensions: [
          Prec.highest(
            keymap.of([
              {
                key: 'Mod-Enter',
                run: () => {
                  latest.current.onRun()
                  return true
                },
              },
            ]),
          ),
          lineNumbers(),
          history(),
          drawSelection(),
          bracketMatching(),
          closeBrackets(),
          autocompletion({ icons: false }),
          keymap.of([...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab]),
          suggestions.of(language(latest.current.tables)),
          syntaxHighlighting(colours),
          look,
          placeholder('Paste SQL from ChatGPT or any other tool'),
          EditorView.contentAttributes.of({
            'aria-label': 'SQL editor',
            'aria-describedby': describedBy,
            spellcheck: 'false',
          }),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) latest.current.onChange(update.state.doc.toString())
          }),
        ],
      }),
    })
    editor.current = { view, suggestions }
    return () => {
      view.destroy()
      editor.current = null
    }
  }, [describedBy])

  // Only a change from outside, such as a correction, touches the text and the cursor.
  useEffect(() => {
    const view = editor.current?.view
    if (!view || view.state.doc.toString() === value) return
    view.dispatch({
      changes: { from: 0, to: view.state.doc.length, insert: value },
      selection: { anchor: Math.min(view.state.selection.main.head, value.length) },
    })
  }, [value])

  useEffect(() => {
    const now = editor.current
    now?.view.dispatch({ effects: now.suggestions.reconfigure(language(tables)) })
  }, [tables])

  return <div className="editor" ref={box} />
}
