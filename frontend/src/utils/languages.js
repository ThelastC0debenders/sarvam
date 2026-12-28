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
  CALLING_CUSTOMER: 'Collecting directions',
  AWAITING_VOICE_NOTE: 'Waiting for voice note',
  NEEDS_CLARIFICATION: 'Needs clarification',
  AWAITING_CONFIRMATION: 'Review directions',
  EXTRACTING_LANDMARKS: 'Extracting landmarks',
  TRANSLATING_CUES: 'Translating cues',
  READY_FOR_RIDER: 'Ready for rider',
  NAVIGATING: 'Navigating',
  COMPLETED: 'Completed',
  CLOSED: 'Closed',
}

export const isPipelineRunning = (status) =>
  ['CALLING_CUSTOMER', 'EXTRACTING_LANDMARKS', 'TRANSLATING_CUES'].includes(status)

export const isDraft = status => ['NEEDS_CLARIFICATION', 'AWAITING_CONFIRMATION'].includes(status)
