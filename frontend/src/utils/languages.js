export const LANGUAGES = {
  'hi-IN': 'Hindi',
  'ta-IN': 'Tamil',
  'en-IN': 'English',
  'te-IN': 'Telugu',
  'kn-IN': 'Kannada',
  'ml-IN': 'Malayalam',
}

export const STATUS_LABELS = {
  CREATED: 'Created',
  CALLING_CUSTOMER: 'Calling customer',
  EXTRACTING_LANDMARKS: 'Extracting landmarks',
  TRANSLATING_CUES: 'Translating cues',
  READY_FOR_RIDER: 'Ready for rider',
  NAVIGATING: 'Navigating',
  COMPLETED: 'Completed',
}

export const isPipelineRunning = (status) =>
  ['CALLING_CUSTOMER', 'EXTRACTING_LANDMARKS', 'TRANSLATING_CUES'].includes(status)
