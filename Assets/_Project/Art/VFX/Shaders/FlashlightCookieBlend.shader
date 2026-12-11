// Chhalawa/VFX/FlashlightProjector — flashlight cone + animated lens cookie, additive, URP safe.
// The cookie texture is authored as a radial grime/crack pattern; it rotates slowly so the beam reads
// as a real torch rather than a static spotlight.
Shader "Chhalawa/VFX/FlashlightProjector"
{
    Properties
    {
        _Color ("Beam Colour", Color) = (1.0, 0.94, 0.82, 1)
        _CookieTex ("Lens Cookie", 2D) = "white" {}
        _CookieRotation ("Cookie Spin (deg/s)", Float) = 6
        _Intensity ("Intensity", Range(0, 8)) = 2.2
        _EdgeSoftness ("Edge Softness", Range(0.01, 1)) = 0.35
        _InnerCone ("Inner Cone", Range(0, 1)) = 0.55
        _Battery ("Battery 0-1", Range(0, 1)) = 1
        _Flicker ("Flicker Amount", Range(0, 1)) = 0.18
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Transparent"
            "RenderPipeline" = "UniversalPipeline"
            "Queue" = "Transparent+10"
        }

        Pass
        {
            Name "Beam"
            Tags { "LightMode" = "UniversalForward" }

            Blend One One
            ZWrite Off
            Cull Off

            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex BeamVertex
            #pragma fragment BeamFragment
            #pragma multi_compile_fog
            #pragma multi_compile_instancing

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/DeclareDepthTexture.hlsl"

            TEXTURE2D(_CookieTex); SAMPLER(sampler_CookieTex);

            CBUFFER_START(UnityPerMaterial)
                float4 _Color;
                float4 _CookieTex_ST;
                float _CookieRotation;
                float _Intensity;
                float _EdgeSoftness;
                float _InnerCone;
                float _Battery;
                float _Flicker;
            CBUFFER_END

            struct Attributes
            {
                float4 positionOS : POSITION;
                float2 uv : TEXCOORD0;
                UNITY_VERTEX_INPUT_INSTANCE_ID
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 positionWS : TEXCOORD1;
                float4 screenPos : TEXCOORD2;
                float fogFactor : TEXCOORD3;
                UNITY_VERTEX_INPUT_INSTANCE_ID
                UNITY_VERTEX_OUTPUT_STEREO
            };

            Varyings BeamVertex(Attributes input)
            {
                Varyings output = (Varyings)0;
                UNITY_SETUP_INSTANCE_ID(input);
                UNITY_TRANSFER_INSTANCE_ID(input, output);
                UNITY_INITIALIZE_VERTEX_OUTPUT_STEREO(output);

                VertexPositionInputs positions = GetVertexPositionInputs(input.positionOS.xyz);
                output.positionWS = positions.positionWS;
                output.positionCS = positions.positionCS;
                output.screenPos = ComputeScreenPos(positions.positionCS);
                output.uv = TRANSFORM_TEX(input.uv, _CookieTex_ST);
                output.fogFactor = ComputeFogFactor(positions.positionCS.z);
                return output;
            }

            float2 RotateUV(float2 uv, float radians)
            {
                float s = sin(radians);
                float c = cos(radians);
                uv -= 0.5;
                uv = float2(uv.x * c - uv.y * s, uv.x * s + uv.y * c);
                return uv + 0.5;
            }

            half4 BeamFragment(Varyings input) : SV_Target
            {
                UNITY_SETUP_INSTANCE_ID(input);

                // Radial falloff across the beam quad.
                float radial = saturate(1.0 - length(input.uv - 0.5) * 2.0);
                float mask = smoothstep(0.0, _EdgeSoftness, radial) * saturate(radial / max(0.01, 1.0 - _InnerCone));

                float spin = _Time.y * radians(_CookieRotation);
                float2 cookieUv = RotateUV(input.uv, spin);
                float cookie = SAMPLE_TEXTURE2D(_CookieTex, sampler_CookieTex, cookieUv).r;

                // Battery droop + subtle flicker keeps the torch feeling physical.
                float flicker = 1.0 - _Flicker * (0.5 + 0.5 * sin(_Time.y * 23.0) * sin(_Time.y * 7.3));
                float batteryGain = lerp(0.35, 1.0, saturate(_Battery));
                float intensity = _Intensity * mask * cookie * flicker * batteryGain;

                // Soft-fade against scene geometry to avoid hard cuts where the beam meets a wall.
                float2 screenUv = input.screenPos.xy / max(1e-5, input.screenPos.w);
                float sceneDepth = LinearEyeDepth(SampleSceneDepth(screenUv), _ZBufferParams);
                float fragmentDepth = LinearEyeDepth(input.positionCS.z, _ZBufferParams);
                intensity *= saturate((sceneDepth - fragmentDepth) * 2.0);

                half3 color = _Color.rgb * intensity;
                color = MixFog(color, input.fogFactor);
                return half4(color * _Color.a, 1);
            }
            ENDHLSL
        }
    }

    Fallback Off
}
