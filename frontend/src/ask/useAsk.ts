import { navigate } from '../router'
import { useAsking, useData } from '../workspace'

/** Asks a question about the current data from any page, and shows the answer on Ask. */
export function useAsk() {
  const { dataset } = useData()
  const { main, setQuestion } = useAsking()
  return (text: string) => {
    const question = text.trim()
    if (!dataset || question === '') return
    setQuestion(question)
    navigate('/ask')
    main.start({ dataset_id: dataset.id, question }, question)
  }
}
