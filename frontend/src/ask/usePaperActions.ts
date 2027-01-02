import type { AnswerRequest } from '../api'
import { withoutFences } from '../format'
import type { PaperActions } from '../paper/WorkingPaper'
import { navigate } from '../router'
import { useAsking, useData } from '../workspace'

export const OWN_QUERY = 'Your query'

/** What the buttons on a working paper do, for an answer about `datasetId`. */
export function usePaperActions(request: AnswerRequest | null): PaperActions {
  const { dataset, select } = useData()
  const { setSql, setQuestion, main } = useAsking()
  const datasetId = request?.dataset_id ?? dataset?.id ?? ''

  function openEditor(sql: string) {
    if (dataset?.id !== datasetId) select(datasetId)
    setSql(sql)
    navigate('/ask?mode=sql')
  }

  return {
    editSql: openEditor,
    useSql: (sql) => {
      openEditor(sql)
      main.start({ dataset_id: datasetId, sql }, OWN_QUERY)
    },
    breakDown: ({ question, choice }) => {
      if (dataset?.id !== datasetId) select(datasetId)
      setQuestion(question)
      navigate('/ask')
      main.start({ dataset_id: datasetId, build: choice }, question)
    },
    choose: (choice) => {
      if (request && 'question' in request) {
        const { question } = request
        main.start({ dataset_id: datasetId, question, choice }, `${question} (${choice})`)
      }
    },
  }
}

/** Puts SQL from another tool in the editor and checks it, on any dataset. */
export function useCheckSql() {
  const { dataset, select } = useData()
  const { setSql, main } = useAsking()
  return (text: string, datasetId: string) => {
    const sql = withoutFences(text)
    if (dataset?.id !== datasetId) select(datasetId)
    setSql(sql)
    navigate('/ask?mode=sql')
    main.start({ dataset_id: datasetId, sql }, OWN_QUERY)
  }
}
