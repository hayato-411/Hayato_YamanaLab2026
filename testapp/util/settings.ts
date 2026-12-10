import questions from '../public/initialData/settings.json'

export type Settings = {
    'init': {},
    'user': {}
}

export function settingsList(): Settings {
    return questions
}
