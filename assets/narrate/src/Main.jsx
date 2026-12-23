import React, {useEffect, useState} from 'react';
import {
  AbsoluteFill,
  Audio,
  Easing,
  Sequence,
  continueRender,
  delayRender,
  interpolate,
  interpolateColors,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';

export const FPS = 30;

const BG = '#faf9f5';
const INK = '#1f1e1d';
const DIM = '#a39e94';
const ACCENT = '#c96442';
const RULE = '#e2ded4';
const MARGIN = 150;
const BODY_ROOM = 560;

// Chromium resolves document.fonts.ready before any text is on the page, so the first
// frames render in the fallback face unless each weight is loaded and awaited by name
// (docs/dynamic-deck-lab-2026-10-14.md § 踩到的坑, 1).
const useFonts = () => {
  const [handle] = useState(() => delayRender('fonts'));
  useEffect(() => {
    const faces = [
      new FontFace('ENS', `url(${staticFile('ENSFont.woff2')})`, {weight: '400'}),
      new FontFace('ENS', `url(${staticFile('ENSFont-Bold.woff2')})`, {weight: '700'}),
    ];
    Promise.all(faces.map((f) => f.load())).then((loaded) => {
      loaded.forEach((f) => document.fonts.add(f));
      continueRender(handle);
    });
  }, [handle]);
};

const bulletSize = (bullets, room) => {
  for (const size of [48, 44, 40, 36, 32, 30, 28]) {
    const perLine = Math.floor((1920 - 2 * MARGIN - 70) / size);
    const lines = bullets.reduce((n, b) => n + Math.ceil(b.length / perLine), 0);
    if (lines * size * 1.5 + (bullets.length - 1) * size * 0.6 <= room) {
      return size;
    }
  }
  return 28;
};

const Backdrop = () => {
  const frame = useCurrentFrame();
  const drift = Math.sin(frame / 240) * 60;
  return (
    <AbsoluteFill style={{backgroundColor: BG, overflow: 'hidden'}}>
      <div
        style={{
          position: 'absolute',
          width: 900,
          height: 900,
          right: -260 + drift,
          top: -380 - drift / 2,
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(201,100,66,0.13) 0%, rgba(201,100,66,0) 68%)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          width: 700,
          height: 700,
          left: -300 - drift / 2,
          bottom: -360 + drift / 3,
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(31,30,29,0.06) 0%, rgba(31,30,29,0) 70%)',
        }}
      />
    </AbsoluteFill>
  );
};

const Bullet = ({text, size, at, nextAt}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({frame: frame - at, fps, config: {damping: 16, stiffness: 120, mass: 0.7}});
  const dimmed = nextAt === null ? 0 : interpolate(frame, [nextAt, nextAt + 12], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const colour = interpolateColors(dimmed, [0, 1], [INK, DIM]);
  const dot = interpolateColors(dimmed, [0, 1], [ACCENT, RULE]);
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'flex-start',
        marginBottom: size * 0.6,
        opacity: enter,
        transform: `translateY(${(1 - enter) * 46}px)`,
      }}
    >
      <div
        style={{
          flex: 'none',
          width: size * 0.42,
          height: size * 0.42,
          marginTop: size * 0.54,
          marginRight: size * 0.75,
          borderRadius: '50%',
          backgroundColor: dot,
          transform: `scale(${0.4 + 0.6 * enter + 0.35 * (1 - dimmed) * Math.max(0, 1 - Math.abs(frame - at - 10) / 10)})`,
        }}
      />
      <div style={{fontSize: size, lineHeight: 1.5, color: colour, fontWeight: 400}}>{text}</div>
    </div>
  );
};

const Slide = ({slide, index, count}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();
  const start = Math.round(slide.start * fps);
  const titleIn = spring({frame: frame - 4, fps, config: {damping: 18, stiffness: 110}});
  const kickerIn = spring({frame, fps, config: {damping: 20, stiffness: 140}});
  const ruleIn = interpolate(frame, [8, 30], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
  const exit = interpolate(frame, [durationInFrames - 12, durationInFrames], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.in(Easing.cubic)});
  const titleSize = slide.title.length > 44 ? 44 : slide.title.length > 26 ? 50 : slide.title.length > 20 ? 58 : 68;
  const titleLines = Math.ceil((slide.title.length * titleSize) / (1920 - 2 * MARGIN));
  const size = bulletSize(slide.bullets, BODY_ROOM - (titleLines - 1) * titleSize * 1.25);
  return (
    <AbsoluteFill style={{padding: `96px ${MARGIN}px 0`, opacity: 1 - exit, transform: `translateY(${-exit * 30}px)`}}>
      <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', height: 44}}>
        <div style={{fontSize: 34, fontWeight: 700, color: ACCENT, opacity: kickerIn, transform: `translateX(${(1 - kickerIn) * -40}px)`}}>{slide.kicker}</div>
        <div style={{fontSize: 28, color: DIM, opacity: kickerIn, fontVariantNumeric: 'tabular-nums'}}>
          {String(index + 1).padStart(2, '0')} / {count}
        </div>
      </div>
      <div style={{fontSize: titleSize, fontWeight: 700, color: INK, marginTop: 12, lineHeight: 1.25, opacity: titleIn, transform: `translateY(${(1 - titleIn) * 40}px)`}}>
        {slide.title}
      </div>
      <div style={{width: 140, height: 7, backgroundColor: ACCENT, marginTop: 26, transform: `scaleX(${ruleIn})`, transformOrigin: 'left'}} />
      <div style={{marginTop: 56}}>
        {slide.bullets.map((b, i) => (
          <Bullet
            key={i}
            text={b}
            size={size}
            at={Math.round(slide.reveal[i] * fps) - start}
            nextAt={slide.dim[i] === null ? null : Math.round(slide.dim[i] * fps) - start}
          />
        ))}
      </div>
    </AbsoluteFill>
  );
};

const Subtitle = ({subs}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const cue = subs.find(([s, e]) => t >= s && t < e);
  if (!cue) {
    return null;
  }
  const since = frame - Math.round(cue[0] * fps);
  const pop = interpolate(since, [0, 5], [0, 1], {extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
  return (
    <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 62}}>
      <div
        style={{
          fontSize: cue[2].length > 28 ? 44 : 54,
          fontWeight: 700,
          color: '#fff',
          backgroundColor: 'rgba(24,23,22,0.86)',
          padding: '14px 38px 18px',
          borderRadius: 18,
          opacity: 0.4 + 0.6 * pop,
          transform: `translateY(${(1 - pop) * 10}px)`,
          whiteSpace: 'nowrap',
        }}
      >
        {cue[2]}
      </div>
    </AbsoluteFill>
  );
};

const Progress = () => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  return (
    <AbsoluteFill style={{justifyContent: 'flex-end'}}>
      <div style={{height: 10, backgroundColor: RULE}}>
        <div style={{height: 10, width: `${(frame / durationInFrames) * 100}%`, backgroundColor: ACCENT}} />
      </div>
    </AbsoluteFill>
  );
};

export const Main = ({slides, subs, audio}) => {
  useFonts();
  const {fps} = useVideoConfig();
  return (
    <AbsoluteFill style={{fontFamily: 'ENS, "PingFang TC", "Noto Sans CJK TC", sans-serif'}}>
      <Backdrop />
      {slides.map((slide, i) => {
        const from = Math.round(slide.start * fps);
        const to = Math.round(slide.end * fps);
        return (
          <Sequence key={i} from={from} durationInFrames={to - from}>
            <Slide slide={slide} index={i} count={slides.length} />
          </Sequence>
        );
      })}
      <Subtitle subs={subs} />
      <Progress />
      {audio ? <Audio src={staticFile(audio)} /> : null}
    </AbsoluteFill>
  );
};
