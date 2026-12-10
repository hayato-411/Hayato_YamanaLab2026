export function setLocalStorage(value: object) {
    if(typeof window === 'undefined') return
    for(let key in value) {
        localStorage.setItem(key, value[key]);
    }
}

export function getLocalStorage(key: string) :string {
    if(typeof window === 'undefined') return null
    return localStorage.getItem(key)
}

export function removeLocalStorage(...keys: string[]) {
    if(typeof window === 'undefined') return
    for(const key of keys) localStorage.removeItem(key)
}