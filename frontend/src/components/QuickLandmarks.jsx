import { useState } from 'react'

const PLACES = [
  'ATM',
  'petrol pump',
  'traffic signal',
  'medical shop',
  'hospital',
  'bus stop',
  'temple',
  'mosque',
  'church',
  'school',
  'tea stall',
  'grocery shop',
  'water tank',
  'security cabin',
]
const GATES = ['red gate', 'blue gate', 'green gate', 'yellow gate', 'white gate', 'black gate']
const MOVES = ['Go straight past the', 'Turn left at the', 'Turn right at the']
const STOPS = ['Stop near the', 'Stop opposite the']

const STEPS = [
  { label: 'First', actions: MOVES, places: PLACES },
  { label: 'Then', actions: MOVES, places: PLACES },
  { label: 'Arrive', actions: STOPS, places: [...GATES, ...PLACES] },
]

/** Builds directions from yes-or-no questions when the customer cannot be heard clearly. */
export default function QuickLandmarks({ disabled, onUse }) {
  const [steps, setSteps] = useState(STEPS.map(({ actions }) => ({ action: actions[0], place: '' })))

  const update = (index, change) =>
    setSteps(steps.map((step, i) => (i === index ? { ...step, ...change } : step)))

  return (
    <fieldset className="space-y-3 rounded-lg border border-neutral-300 p-4 text-sm" disabled={disabled}>
      <legend className="px-1 font-semibold">Quick landmarks</legend>
      <p className="text-neutral-600">Read each step to the customer and choose what they confirm.</p>
      {STEPS.map(({ label, actions, places }, index) => (
        <div key={label} className="grid grid-cols-[3.5rem_1fr_1fr] items-center gap-2">
          <span>{label}</span>
          <select
            className="field"
            aria-label={`${label}: action`}
            value={steps[index].action}
            onChange={(event) => update(index, { action: event.target.value })}
          >
            {actions.map((action) => (
              <option key={action}>{action}</option>
            ))}
          </select>
          <select
            className="field"
            aria-label={`${label}: landmark`}
            value={steps[index].place}
            onChange={(event) => update(index, { place: event.target.value })}
          >
            <option value="">Choose</option>
            {places.map((place) => (
              <option key={place}>{place}</option>
            ))}
          </select>
        </div>
      ))}
      <button
        type="button"
        className="btn-secondary w-full"
        disabled={disabled || steps.some(({ place }) => !place)}
        onClick={() => onUse(steps.map(({ action, place }) => `${action} ${place}.`).join(' '))}
      >
        Use these landmarks
      </button>
    </fieldset>
  )
}
