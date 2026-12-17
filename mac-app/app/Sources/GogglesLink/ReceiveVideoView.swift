// Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
//
// MAC-PIPELINE: hosts the receive player's AVSampleBufferDisplayLayer in a SwiftUI view.
// The layer is owned by the ReceiveSessionModel's display sink and touched only on the main
// actor (the player's display scheduler is the main queue). Enqueue is not presentation:
// this view shows whatever the layer presents; the UI labels decoded/enqueued counts as
// such and never claims a picture was shown from headless evidence.
import AVFoundation
import SwiftUI

struct ReceiveVideoView: NSViewRepresentable {
    let layer: AVSampleBufferDisplayLayer

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        view.wantsLayer = true
        layer.removeFromSuperlayer()
        layer.frame = view.bounds
        layer.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        layer.videoGravity = .resizeAspect
        view.layer?.addSublayer(layer)
        return view
    }

    func updateNSView(_ nsView: NSView, context: Context) {
        layer.frame = nsView.bounds
    }

    static func dismantleNSView(_ nsView: NSView, coordinator: ()) {
        // The layer outlives the view (the model owns it); just detach it.
        nsView.layer?.sublayers?.forEach { $0.removeFromSuperlayer() }
    }
}