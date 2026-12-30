import { useRef, useState, type SyntheticEvent } from 'react'
import { Dialog } from '../Dialog'
import { useWorkspace } from '../workspace'
import { cellsToCsv } from './cells'

interface ButtonProps {
  words: string
  quiet?: boolean
}

/** Opens the file picker, for one or more CSV files. */
export function AddFilesButton({ words, quiet = false }: ButtonProps) {
  const { addFiles, busy } = useWorkspace()
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".csv,text/csv"
        multiple
        hidden
        aria-label={words}
        onChange={(event) => {
          const files = [...(event.target.files ?? [])]
          // Emptied, so that picking the same file again still counts as a change.
          event.target.value = ''
          addFiles(files)
        }}
      />
      <button
        type="button"
        className={quiet ? 'button quiet' : 'button'}
        disabled={busy !== null}
        onClick={() => input.current?.click()}
      >
        {words}
      </button>
    </>
  )
}

export function PasteButton({ words }: { words: string }) {
  const { busy } = useWorkspace()
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        type="button"
        className="button quiet"
        disabled={busy !== null}
        onClick={() => {
          setOpen(true)
        }}
      >
        {words}
      </button>
      {open && (
        <PasteDialog
          onClose={() => {
            setOpen(false)
          }}
        />
      )}
    </>
  )
}

function PasteDialog({ onClose }: { onClose: () => void }) {
  const { addFiles } = useWorkspace()
  const [name, setName] = useState('my_table')
  const [cells, setCells] = useState('')
  const [problem, setProblem] = useState('')

  function submit(event: SyntheticEvent) {
    event.preventDefault()
    const csv = cellsToCsv(cells)
    if (csv.split('\n').length < 2) {
      setProblem('Paste a header row and at least one row under it.')
      return
    }
    onClose()
    addFiles([new File([csv], `${name.trim() || 'my_table'}.csv`, { type: 'text/csv' })])
  }

  return (
    <Dialog title="Paste a table" onClose={onClose}>
      <form onSubmit={submit}>
        <p>Copy cells in Excel or Google Sheets, including the header row, and paste them here.</p>
        <label>
          Name
          <input
            className="field"
            value={name}
            maxLength={40}
            onChange={(event) => {
              setName(event.target.value)
            }}
          />
        </label>
        <label>
          Cells
          <textarea
            className="box area tall"
            value={cells}
            aria-invalid={problem !== ''}
            onChange={(event) => {
              setCells(event.target.value)
            }}
          />
        </label>
        {problem !== '' && (
          <p className="field-problem" role="alert">
            {problem}
          </p>
        )}
        <div className="dialog-buttons">
          <button type="button" className="button quiet" onClick={onClose}>
            Cancel
          </button>
          <button className="button">Add table</button>
        </div>
      </form>
    </Dialog>
  )
}
