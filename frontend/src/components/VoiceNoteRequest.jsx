import { useState } from 'react'

/** The message that asks a customer for a voice note. Dispatch opens the app and presses send. */
export default function VoiceNoteRequest({ request, language, reason }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(request.message)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section className="space-y-3 rounded-lg border border-black p-4 text-sm">
      <h3 className="font-semibold">Ask for a voice note</h3>
      <p>{reason}</p>
      <p lang={language} className="whitespace-pre-line rounded-lg bg-neutral-100 p-3 leading-relaxed">
        {request.message}
      </p>
      <div className="flex flex-wrap gap-2">
        {request.whatsapp_url && (
          <a className="btn-primary" href={request.whatsapp_url} target="_blank" rel="noreferrer">
            Open in WhatsApp
          </a>
        )}
        {request.sms_url && (
          <a className="btn-secondary" href={request.sms_url}>
            Open in SMS
          </a>
        )}
        <button type="button" className="btn-secondary" onClick={copy}>
          {copied ? 'Copied' : 'Copy message'}
        </button>
      </div>
      <p className="text-neutral-600">
        {request.whatsapp_url
          ? 'Nothing is sent until you press send. When the reply arrives, save it and upload it here.'
          : 'This number cannot be messaged from here. Upload any recording as the reply.'}
      </p>
    </section>
  )
}
