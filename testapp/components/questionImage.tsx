import bounds from '../util/questionImageBounds.json'
export default function QuestionImage({src, alt}: {src: string; alt: string}) {
    const number = src.match(/\/Q(\d+)\.png$/)?.[1]
    const crop = bounds[number]
    if (!crop) return <img src={src} alt={alt} draggable={false} style={{display: 'block', width: '100%'}} />
    return <div style={{width: '100%', aspectRatio: `${crop.width} / ${crop.height}`, position: 'relative', overflow: 'hidden'}}>
        <img src={src} alt={alt} draggable={false} style={{position: 'absolute', maxWidth: 'none', width: `${crop.sourceWidth / crop.width * 100}%`, height: 'auto', left: `${-crop.x / crop.width * 100}%`, top: `${-crop.y / crop.height * 100}%`, pointerEvents: 'none'}} />
    </div>
}
