import questions from '../public/initialData/questions.json'

export type Content = {
  'sentence': string,
  'mode': string
}

export type Question = {
  'number': string,
  'contents': Content[],
  'diagram'?: string
}

export function questionList(): Question[] {
  return questions
}
