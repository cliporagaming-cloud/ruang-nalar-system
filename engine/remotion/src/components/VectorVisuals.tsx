import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import type { VisualType } from '../types/scenePlan';
import { RN_FONTS, RN_PALETTE } from '../theme/tokens';

interface VectorVisualsProps {
  visualType: VisualType;
  labels?: string[];
  accentColor?: string;
  size: number;
}

export const VectorVisuals: React.FC<VectorVisualsProps> = ({
  visualType,
  labels = [],
  accentColor = RN_PALETTE.amber,
  size,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 110 },
  });

  const pulse = Math.sin((frame / fps) * 2.2) * 0.5 + 0.5;
  const rotateDeg = interpolate(frame, [0, 300], [0, 360]);

  const l0 = labels[0] || 'Konsep';
  const l1 = labels[1] || 'Proses';
  const l2 = labels[2] || 'Insight';
  const l3 = labels[3] || 'Aksi';

  const cardBg = RN_PALETTE.navyCard;
  const strokeMain = accentColor || RN_PALETTE.amber;
  const teal = RN_PALETTE.tealBright;
  const ivory = RN_PALETTE.ivory;

  return (
    <div
      style={{
        width: size,
        height: size,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        transform: `scale(${interpolate(enter, [0, 1], [0.9, 1])})`,
        opacity: interpolate(enter, [0, 1], [0, 1]),
      }}
    >
      {visualType === 'kinetic_title' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <circle cx="200" cy="200" r="145" fill="none" stroke={teal} strokeWidth="3" strokeDasharray="10 8" />
          <g transform={`rotate(${rotateDeg * 0.25} 200 200)`}>
            <circle cx="200" cy="55" r="10" fill={strokeMain} />
            <circle cx="345" cy="200" r="8" fill={ivory} />
            <circle cx="200" cy="345" r="10" fill={teal} />
          </g>
          <circle cx="200" cy="200" r={88 + pulse * 6} fill={cardBg} stroke={strokeMain} strokeWidth="4" />
          <text x="200" y="192" textAnchor="middle" fill={strokeMain} fontSize="22" fontWeight="700" fontFamily={RN_FONTS.heading}>
            {l0}
          </text>
          <text x="200" y="224" textAnchor="middle" fill={ivory} fontSize="16" fontFamily={RN_FONTS.body}>
            {l1}
          </text>
        </svg>
      )}

      {visualType === 'thought_loop' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <circle cx="200" cy="200" r="120" fill="none" stroke={strokeMain} strokeWidth="4" strokeDasharray="16 10" />
          <g transform={`rotate(${rotateDeg * 0.4} 200 200)`}>
            <polygon points="200,68 214,90 186,90" fill={strokeMain} />
            <polygon points="332,200 310,214 310,186" fill={strokeMain} />
          </g>
          {[
            { x: 200, y: 78, txt: l0 },
            { x: 322, y: 200, txt: l1 },
            { x: 200, y: 322, txt: l2 },
            { x: 78, y: 200, txt: l3 },
          ].map((node, idx) => (
            <g key={idx}>
              <rect x={node.x - 62} y={node.y - 24} width="124" height="48" rx="14" fill={cardBg} stroke={idx % 2 === 0 ? strokeMain : teal} strokeWidth="3" />
              <text x={node.x} y={node.y + 6} textAnchor="middle" fill={ivory} fontSize="14" fontWeight="700" fontFamily={RN_FONTS.body}>
                {node.txt.slice(0, 15)}
              </text>
            </g>
          ))}
        </svg>
      )}

      {visualType === 'balance_scale' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <line x1="200" y1="90" x2="200" y2="320" stroke={ivory} strokeWidth="6" strokeLinecap="round" />
          <rect x="130" y="320" width="140" height="18" rx="9" fill={teal} />
          <g transform={`rotate(${Math.sin((frame / fps) * 1.6) * 8} 200 130)`}>
            <line x1="75" y1="130" x2="325" y2="130" stroke={strokeMain} strokeWidth="7" strokeLinecap="round" />
            <rect x="35" y="165" width="125" height="62" rx="12" fill={cardBg} stroke={teal} strokeWidth="3" />
            <text x="97" y="202" textAnchor="middle" fill={ivory} fontSize="14" fontWeight="700" fontFamily={RN_FONTS.body}>
              {l0.slice(0, 16)}
            </text>
            <rect x="240" y="165" width="125" height="62" rx="12" fill={cardBg} stroke={strokeMain} strokeWidth="3" />
            <text x="302" y="202" textAnchor="middle" fill={strokeMain} fontSize="14" fontWeight="700" fontFamily={RN_FONTS.body}>
              {l1.slice(0, 16)}
            </text>
          </g>
          <circle cx="200" cy="130" r="12" fill={strokeMain} />
        </svg>
      )}

      {visualType === 'emotion_wave' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <rect x="30" y="70" width="340" height="260" rx="22" fill={cardBg} stroke={teal} strokeWidth="2" />
          <line x1="55" y1="200" x2="345" y2="200" stroke={ivory} strokeOpacity="0.25" strokeWidth="2" />
          <path
            d={`M 55 200 Q 125 ${110 + pulse * 30}, 200 200 T 345 200`}
            fill="none"
            stroke={strokeMain}
            strokeWidth="6"
            strokeLinecap="round"
          />
          <circle cx="128" cy={155 + pulse * 15} r="10" fill={strokeMain} />
          <circle cx="272" cy={245 - pulse * 15} r="10" fill={teal} />
          <text x="200" y="110" textAnchor="middle" fill={ivory} fontSize="17" fontWeight="700" fontFamily={RN_FONTS.heading}>
            {l0}
          </text>
          <text x="200" y="305" textAnchor="middle" fill={strokeMain} fontSize="15" fontFamily={RN_FONTS.body}>
            {l1}
          </text>
        </svg>
      )}

      {visualType === 'boundary_circles' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <circle cx="200" cy="200" r="150" fill="none" stroke={teal} strokeWidth="3" strokeDasharray="12 8" />
          <circle cx="200" cy="200" r={105 + pulse * 5} fill={`${teal}33`} stroke={strokeMain} strokeWidth="4" />
          <circle cx="200" cy="200" r="60" fill={cardBg} stroke={ivory} strokeWidth="3" />
          <text x="200" y="206" textAnchor="middle" fill={ivory} fontSize="16" fontWeight="700" fontFamily={RN_FONTS.heading}>
            {l0.slice(0, 14)}
          </text>
          <text x="200" y="82" textAnchor="middle" fill={strokeMain} fontSize="14" fontWeight="700" fontFamily={RN_FONTS.body}>
            {l1.slice(0, 20)}
          </text>
        </svg>
      )}

      {visualType === 'step_ladder' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          {[0, 1, 2].map((i) => {
            const stepDelay = interpolate(frame - i * 8, [0, 15], [0, 1], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            });
            const y = 265 - i * 74;
            const x = 60 + i * 50;
            const lbl = labels[i] || `Langkah ${i + 1}`;
            return (
              <g key={i} opacity={stepDelay}>
                <rect x={x} y={y} width={220 - i * 15} height="54" rx="12" fill={cardBg} stroke={i === 2 ? strokeMain : teal} strokeWidth="3" />
                <text x={x + 22} y={y + 33} fill={i === 2 ? strokeMain : ivory} fontSize="16" fontWeight="700" fontFamily={RN_FONTS.body}>
                  {i + 1}. {lbl.slice(0, 18)}
                </text>
              </g>
            );
          })}
        </svg>
      )}

      {visualType === 'comparison_cards' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <rect x="28" y="85" width="160" height="230" rx="18" fill={cardBg} stroke={teal} strokeWidth="3" />
          <text x="108" y="135" textAnchor="middle" fill={RN_PALETTE.ivoryMuted} fontSize="15" fontWeight="700" fontFamily={RN_FONTS.heading}>
            POLA LAMA
          </text>
          <text x="108" y="205" textAnchor="middle" fill={ivory} fontSize="16" fontWeight="700" fontFamily={RN_FONTS.body}>
            {l0.slice(0, 16)}
          </text>

          <rect x="212" y="85" width="160" height="230" rx="18" fill={cardBg} stroke={strokeMain} strokeWidth="4" />
          <text x="292" y="135" textAnchor="middle" fill={strokeMain} fontSize="15" fontWeight="700" fontFamily={RN_FONTS.heading}>
            RESPON SADAR
          </text>
          <text x="292" y="205" textAnchor="middle" fill={ivory} fontSize="16" fontWeight="700" fontFamily={RN_FONTS.body}>
            {l1.slice(0, 16)}
          </text>
        </svg>
      )}

      {visualType === 'mind_network' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <line x1="200" y1="100" x2="105" y2="270" stroke={teal} strokeWidth="4" />
          <line x1="200" y1="100" x2="295" y2="270" stroke={strokeMain} strokeWidth="4" />
          <line x1="105" y1="270" x2="295" y2="270" stroke={ivory} strokeOpacity="0.4" strokeWidth="3" />
          {[
            { x: 200, y: 100, lbl: l0, col: strokeMain },
            { x: 105, y: 270, lbl: l1, col: teal },
            { x: 295, y: 270, lbl: l2, col: strokeMain },
          ].map((n, i) => (
            <g key={i}>
              <circle cx={n.x} cy={n.y} r={46 + pulse * 3} fill={cardBg} stroke={n.col} strokeWidth="4" />
              <text x={n.x} y={n.y + 5} textAnchor="middle" fill={ivory} fontSize="13" fontWeight="700" fontFamily={RN_FONTS.body}>
                {n.lbl.slice(0, 13)}
              </text>
            </g>
          ))}
        </svg>
      )}

      {visualType === 'cta_card' && (
        <svg viewBox="0 0 400 400" width={size} height={size}>
          <rect x="40" y="95" width="320" height="210" rx="24" fill={cardBg} stroke={strokeMain} strokeWidth="4" />
          <rect x="115" y="130" width="170" height="34" rx="17" fill={strokeMain} />
          <text x="200" y="153" textAnchor="middle" fill={RN_PALETTE.navy} fontSize="15" fontWeight="800" fontFamily={RN_FONTS.heading}>
            {l0.slice(0, 18)}
          </text>
          <text x="200" y="212" textAnchor="middle" fill={ivory} fontSize="20" fontWeight="700" fontFamily={RN_FONTS.heading}>
            {l1.slice(0, 22)}
          </text>
          <text x="200" y="255" textAnchor="middle" fill={RN_PALETTE.ivoryMuted} fontSize="14" fontFamily={RN_FONTS.body}>
            ruangnalar.id
          </text>
        </svg>
      )}
    </div>
  );
};
