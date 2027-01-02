import { useEffect } from 'react'
import { QUESTION_BOX_ID } from '../ask/QuestionForm'
import { navigate } from '../router'

/** "/" goes to the question box from any page, unless something is being typed.
    Ctrl K, or Cmd K on a Mac, opens Find from anywhere. */
export function useShortcuts(openFind: () => void) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey) && !event.altKey) {
        event.preventDefault()
        openFind()
        return
      }
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return
      const at = event.target instanceof Element ? event.target : null
      if (at?.closest('input, textarea, select, dialog, [contenteditable="true"]')) return
      event.preventDefault()
      navigate('/ask')
      // The page may have to be drawn first.
      setTimeout(() => document.getElementById(QUESTION_BOX_ID)?.focus())
    }
    addEventListener('keydown', onKey)
    return () => {
      removeEventListener('keydown', onKey)
    }
  }, [openFind])
}
