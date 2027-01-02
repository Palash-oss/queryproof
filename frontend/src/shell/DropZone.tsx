import { useEffect, useState } from 'react'
import { useData } from '../workspace'

/** CSV files can be dropped anywhere on any page. */
export function DropZone() {
  const { addFiles, busy } = useData()
  const [isOver, setIsOver] = useState(false)

  useEffect(() => {
    const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes('Files') ?? false
    const over = (event: DragEvent) => {
      if (!hasFiles(event)) return
      event.preventDefault()
      setIsOver(true)
    }
    const leave = (event: DragEvent) => {
      // Moving between elements also fires this, but then there is a next element.
      if (event.relatedTarget === null) setIsOver(false)
    }
    const drop = (event: DragEvent) => {
      if (!hasFiles(event)) return
      event.preventDefault()
      setIsOver(false)
      if (busy === null) addFiles([...(event.dataTransfer?.files ?? [])])
    }
    addEventListener('dragover', over)
    addEventListener('dragleave', leave)
    addEventListener('drop', drop)
    return () => {
      removeEventListener('dragover', over)
      removeEventListener('dragleave', leave)
      removeEventListener('drop', drop)
    }
  }, [addFiles, busy])

  if (!isOver) return null
  return (
    <div className="drop-zone" aria-hidden="true">
      <p>
        Drop your CSV files
        <small>They&apos;ll be read and checked straight away</small>
      </p>
    </div>
  )
}
