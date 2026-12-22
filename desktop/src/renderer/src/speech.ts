import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { api } from './api'
import type { Key } from './i18n'

export interface Playback {
  id: number | string | null
  phase: 'idle' | 'preparing' | 'downloading' | 'speaking'
  percent: number
}

const idle: Playback = { id: null, phase: 'idle', percent: 0 }
const listeners = new Set<() => void>()
let playback = idle
let context: AudioContext | null = null
let source: AudioBufferSourceNode | null = null
let turn = 0

function setPlayback(next: Playback): void {
  playback = next
  listeners.forEach((listener) => listener())
}

export function usePlayback(): Playback {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => playback
  )
}

export function stopSpeaking(): void {
  turn += 1
  source?.stop()
  source = null
  setPlayback(idle)
}

function play(buffer: AudioBuffer): Promise<void> {
  return new Promise((resolve) => {
    source = context!.createBufferSource()
    source.buffer = buffer
    source.connect(context!.destination)
    source.onended = () => resolve()
    source.start()
  })
}

export async function speak(id: number | string, text: string, voice?: string): Promise<void> {
  stopSpeaking()
  const mine = turn
  const active = () => mine === turn
  context ??= new AudioContext()
  setPlayback({ id, phase: 'preparing', percent: 0 })

  const watch = setInterval(async () => {
    const status = await api.get<{ ready: boolean; percent: number }>('/speech/status').catch(() => null)
    if (active() && status && !status.ready && playback.phase !== 'speaking') {
      setPlayback({ id, phase: 'downloading', percent: status.percent })
    }
  }, 700)

  try {
    const { sentences } = await api.post<{ sentences: string[] }>('/speech/text', { text })
    const load = async (sentence: string) => context!.decodeAudioData(await api.audio('/speech/audio', { text: sentence, voice }))
    let next = sentences.length ? load(sentences[0]) : null
    for (let index = 0; next && active(); index++) {
      const buffer = await next
      next = index + 1 < sentences.length ? load(sentences[index + 1]) : null
      next?.catch(() => undefined)
      if (!active()) return
      setPlayback({ id, phase: 'speaking', percent: 100 })
      await play(buffer)
    }
  } finally {
    clearInterval(watch)
    if (active()) setPlayback(idle)
  }
}

export type ListenState = 'off' | 'listening' | 'transcribing'

interface ListenOptions {
  silence: number
  onLive: (text: string) => void
  onDone: (text: string) => void
  onProblem: (problem: Key) => void
}

interface Session {
  finish: () => void
  cancel: () => void
}

export function useListener() {
  const [state, setState] = useState<ListenState>('off')
  const session = useRef<Session | null>(null)
  const meter = useRef<HTMLSpanElement>(null)

  useEffect(() => () => session.current?.cancel(), [])

  async function listen({ silence, onLive, onDone, onProblem }: ListenOptions): Promise<void> {
    session.current?.cancel()
    stopSpeaking()
    let cancelled = false
    let stream: MediaStream
    session.current = { finish: () => (cancelled = true), cancel: () => (cancelled = true) }
    setState('listening')
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      })
    } catch {
      setState('off')
      onProblem('micError')
      return
    }
    if (cancelled) {
      stream.getTracks().forEach((track) => track.stop())
      setState('off')
      return
    }

    const audio = new AudioContext()
    const analyser = audio.createAnalyser()
    audio.createMediaStreamSource(stream).connect(analyser)
    const samples = new Float32Array(analyser.fftSize)
    const recorder = new MediaRecorder(stream)
    const chunks: Blob[] = []
    const started = performance.now()
    let floor = 0.01
    let heardAt = 0
    let sentAt = 0
    let asking = false
    let ended = false

    const recording = () => new Blob(chunks, { type: recorder.mimeType })

    const close = () => {
      ended = true
      clearInterval(timer)
      stream.getTracks().forEach((track) => track.stop())
      void audio.close()
    }

    const askLive = async () => {
      asking = true
      sentAt = performance.now()
      const text = await api.transcribe(recording()).catch(() => '')
      asking = false
      if (!ended && text) onLive(text)
    }

    const timer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples)
      const level = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0) / samples.length)
      const now = performance.now()
      if (!heardAt) floor = Math.min(floor, Math.max(level, 0.002))
      if (level > Math.max(0.012, floor * 3)) heardAt = now
      meter.current?.style.setProperty('--level', String(Math.min(1, level * 9)))
      if (heardAt && !asking && chunks.length > 1 && now - sentAt > 600) void askLive()
      if (heardAt && now - heardAt > silence) recorder.stop()
      else if (!heardAt && now - started > 20000) recorder.stop()
    }, 60)

    recorder.ondataavailable = (event) => chunks.push(event.data)
    recorder.onstop = async () => {
      if (ended) return
      close()
      setState('transcribing')
      let text = ''
      let failed = false
      if (heardAt) {
        try {
          text = await api.transcribe(recording())
        } catch {
          failed = true
        }
      }
      if (cancelled) return
      session.current = null
      setState('off')
      if (text) onDone(text)
      else onProblem(failed ? 'dictationError' : 'noSpeech')
    }
    recorder.start(250)

    session.current = {
      finish: () => recorder.state === 'recording' && recorder.stop(),
      cancel: () => {
        cancelled = true
        if (!ended) {
          close()
          if (recorder.state === 'recording') recorder.stop()
        }
        setState('off')
      }
    }
  }

  return {
    state,
    meter,
    listen,
    finish: () => session.current?.finish(),
    cancel: () => {
      session.current?.cancel()
      session.current = null
    }
  }
}
