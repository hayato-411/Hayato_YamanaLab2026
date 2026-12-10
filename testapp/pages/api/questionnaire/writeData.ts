import { writeUserData } from '../../../server/writeUserData'
export const config = { api: { bodyParser: { sizeLimit: '30mb' } } }
export default writeUserData('questionnaire')
