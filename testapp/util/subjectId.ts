export const SUBJECT_ID_PATTERN = /^[A-Za-z0-9]{1,16}$/

export function isValidSubjectId(value: unknown): value is string {
    return typeof value === 'string' && SUBJECT_ID_PATTERN.test(value)
}
