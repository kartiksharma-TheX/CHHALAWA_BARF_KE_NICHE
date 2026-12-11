// Chhalawa/VFX/SnowDeformationComposite — additive footprint accumulation into the deformation RT.
// Used only by SnowDeformation (Graphics.Blit). Hidden: never shown in the material picker.
Shader "Hidden/Chhalawa/SnowDeformationComposite"
{
    Properties
    {
        _MainTex ("Existing", 2D) = "black" {}
        _StampTex ("Stamp", 2D) = "white" {}
        _StampCenter ("Stamp Centre (uvx, uvy, radius, strength)", Vector) = (0.5, 0.5, 0.05, 0.6)
    }

    SubShader
    {
        Cull Off
        ZWrite Off
        ZTest Always
        Blend Off

        Pass
        {
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "UnityCG.cginc"

            sampler2D _MainTex;
            sampler2D _StampTex;
            float4 _StampCenter;

            struct v2f
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
            };

            v2f Vert(appdata_img input)
            {
                v2f output;
                output.positionCS = UnityObjectToClipPos(input.vertex);
                output.uv = input.texcoord;
                return output;
            }

            fixed4 Frag(v2f input) : SV_Target
            {
                float existing = tex2D(_MainTex, input.uv).r;

                float2 delta = (input.uv - _StampCenter.xy) / max(1e-5, _StampCenter.z);
                float stamp = tex2D(_StampTex, delta * 0.5 + 0.5).r;
                stamp *= step(abs(delta.x), 1.0) * step(abs(delta.y), 1.0);

                float combined = saturate(existing + stamp * _StampCenter.w);
                return fixed4(combined, combined, combined, 1);
            }
            ENDHLSL
        }
    }
}
