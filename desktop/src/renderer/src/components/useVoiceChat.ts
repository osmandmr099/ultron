import { useEffect, useRef, useState } from 'react'
import { useText, type Key } from '../i18n'
import { speak, stopSpeaking, usePlayback, type useListener } from '../speech'
import type { Message } from '../types'

interface Options {
  listener: ReturnType<typeof useListener>
  onHeard: (text: string) => void
  onProblem: (problem: Key | null) => void
  onAsk: (heard: string) => Promise<Message | null>
}

export function useVoiceChat({ listener, onHeard, onProblem, onAsk }: Options) {
  const t = useText()
  const playback = usePlayback()
  const [talking, setTalking] = useState(false)
  const session = useRef(0)
  const interrupted = useRef(false)

  useEffect(() => () => {
    session.current = 0
  }, [])

  function end(reason: Key | null = null) {
    session.current = 0
    setTalking(false)
    onHeard('')
    onProblem(reason)
    listener.cancel()
    stopSpeaking()
  }

  function hearNext(mine: number) {
    if (session.current !== mine) return
    onHeard('')
    void listener.listen({
      silence: 1200,
      onLive: onHeard,
      onDone: (heard) => void answer(heard, mine),
      onProblem: end
    })
  }

  async function answer(heard: string, mine: number) {
    onHeard('')
    const reply = await onAsk(heard)
    if (session.current !== mine) return
    if (!reply) return end()
    try {
      if (reply.content) await speak(reply.id, reply.content)
    } catch {
      if (session.current === mine) end('voiceError')
      return
    }
    if (!interrupted.current) hearNext(mine)
    interrupted.current = false
  }

  function start() {
    onProblem(null)
    interrupted.current = false
    session.current = Date.now()
    setTalking(true)
    hearNext(session.current)
  }

  function interrupt() {
    interrupted.current = true
    stopSpeaking()
    hearNext(session.current)
  }

  const speaking = playback.phase === 'speaking'
  const waiting = playback.phase === 'downloading' ? `${t('downloadingVoice')} ${playback.percent}%` : t('voiceThinking')
  return { talking, speaking, hint: speaking ? t('voiceSpeaking') : waiting, start, end, interrupt }
}
