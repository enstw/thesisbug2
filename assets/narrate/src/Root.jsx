import React from 'react';
import {Composition} from 'remotion';
import {Main, FPS} from './Main';

const EMPTY = {total: 1, slides: [], subs: [], audio: null};

export const Root = () => (
  <Composition
    id="Main"
    component={Main}
    fps={FPS}
    width={1920}
    height={1080}
    durationInFrames={FPS}
    defaultProps={EMPTY}
    calculateMetadata={({props}) => ({durationInFrames: Math.max(1, Math.ceil(props.total * FPS))})}
  />
);
